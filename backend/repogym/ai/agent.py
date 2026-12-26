import json
from sqlalchemy.orm import Session
from ..models import Repository,CodeSymbol
from .provider import ChatProvider, Completion, ProviderError, configured_provider
from .prompts import SYSTEM_PROMPT,user_prompt
from .retrieval import search_repository,read_range,file_outline,symbol_definition,references,dependencies_for,related_tests
from .security import sanitize_messages,sensitive_file_count

MAX_TOOL_CALLS=6
MAX_TOOL_ROUNDS=6
MAX_INITIAL_EVIDENCE_CHARS=18000
MAX_TOOL_RESULT_CHARS=2500

TOOL_SCHEMAS=[{"type":"function","function":{"name":name,"description":desc,"parameters":{"type":"object","properties":props,"required":required,"additionalProperties":False}}} for name,desc,props,required in [
    ("search_repository","Search indexed repository content and symbols",{"query":{"type":"string"}},["query"]),
    ("file_outline","Get indexed symbols for one file",{"path":{"type":"string"}},["path"]),
    ("read_file_range","Read a small line range from an indexed file",{"path":{"type":"string"},"start_line":{"type":"integer"},"end_line":{"type":"integer"}},["path","start_line","end_line"]),
    ("get_symbol","Retrieve exact indexed function or class definitions",{"name":{"type":"string"}},["name"]),
    ("find_references","Find indexed references to a symbol name",{"name":{"type":"string"}},["name"]),
    ("inspect_dependencies","Inspect indexed import/export relationships",{"path":{"type":"string"}},["path"]),
    ("find_related_tests","Find test files related by indexed lexical terms",{"query":{"type":"string"}},["query"])
]]

class ReadOnlyTools:
    def __init__(self,db:Session,repo:Repository):self.db=db;self.repo=repo
    def run(self,name:str,args:dict)->dict:
        try:
            if name=="search_repository": data=search_repository(self.db,self.repo,str(args.get("query",""))[:300])
            elif name=="file_outline": data=file_outline(self.db,self.repo,str(args.get("path",""))[:500])
            elif name=="read_file_range": data=read_range(self.db,self.repo,str(args.get("path",""))[:500],int(args.get("start_line",0)),int(args.get("end_line",0)))
            elif name=="get_symbol": data=symbol_definition(self.db,self.repo,str(args.get("name",""))[:200])
            elif name=="find_references": data=references(self.db,self.repo,str(args.get("name",""))[:200])
            elif name=="inspect_dependencies": data=dependencies_for(self.db,self.repo,str(args.get("path",""))[:500])
            elif name=="find_related_tests": data=related_tests(self.db,self.repo,str(args.get("query",""))[:300])
            else: return {"error":"Tool is not available","citations":[]}
            return {"result":data,"citations":collect_citations(data)}
        except (ValueError,TypeError,OverflowError,OSError) as exc: return {"error":str(exc),"citations":[]}

def collect_citations(value)->list[dict]:
    refs=[]
    if isinstance(value,dict):
        if isinstance(value.get("path"),str) and isinstance(value.get("start_line"),int) and isinstance(value.get("end_line"),int): refs.append({"path":value["path"],"start_line":value["start_line"],"end_line":value["end_line"]})
        for v in value.values(): refs.extend(collect_citations(v))
    elif isinstance(value,list):
        for v in value: refs.extend(collect_citations(v))
    unique=[]
    for ref in refs:
        if ref not in unique:unique.append(ref)
    return unique

def _citation_allowed(ref:dict,allowed:set[tuple[str,int,int]],db:Session,repo:Repository)->bool:
    try:
        path=str(ref["path"]); start=int(ref["start_line"]); end=int(ref["end_line"])
        if not any(p==path and start>=first and end<=last for p,first,last in allowed):return False
        read_range(db,repo,path,start,end)
        return True
    except (KeyError,ValueError,TypeError,OSError,UnicodeDecodeError):return False

def _symbol_allowed(db:Session,repo:Repository,name:str,path:str,start:int,end:int)->bool:
    if not name:return True
    base=name.rsplit(".",1)[-1]
    return db.query(CodeSymbol.id).filter(CodeSymbol.repository_id==repo.id,CodeSymbol.file_path==path,CodeSymbol.name==base,CodeSymbol.start_line>=start,CodeSymbol.end_line<=end).first() is not None

def _bounded_initial_evidence(evidence:list[dict])->list[dict]:
    bounded=[]
    for item in evidence:
        candidate=dict(item)
        snippet=candidate.get("snippet")
        if isinstance(snippet,str) and len(snippet)>2400:
            candidate["snippet"]=snippet[:2400]+"\n[Excerpt shortened for provider context limits.]"
        if len(json.dumps(bounded+[candidate],ensure_ascii=False))>MAX_INITIAL_EVIDENCE_CHARS:break
        bounded.append(candidate)
    return bounded

def _bounded_tool_result(result:dict)->str:
    encoded=json.dumps(result,ensure_ascii=False)
    if len(encoded)<=MAX_TOOL_RESULT_CHARS:return encoded
    compact={"result":"Tool output exceeded the context limit. Ask for a narrower file, symbol, or search query.","citations":result.get("citations",[])[:8]}
    return json.dumps(compact,ensure_ascii=False)

def run_agent(db:Session,repo:Repository,question:str,mode:str="answer",provider:ChatProvider|None=None)->dict:
    provider=provider or configured_provider()
    initial=_bounded_initial_evidence(search_repository(db,repo,question,limit=6))
    allowed={(r["path"],r["start_line"],r["end_line"]) for r in collect_citations(initial)}
    tools=ReadOnlyTools(db,repo); messages=[{"role":"system","content":SYSTEM_PROMPT},{"role":"user","content":user_prompt(question,initial,mode)}]
    total_calls=0; final=None; redacted_count=0
    for round_index in range(MAX_TOOL_ROUNDS):
        messages,redacted=sanitize_messages(messages);redacted_count+=redacted
        completion=provider.complete(messages,TOOL_SCHEMAS)
        if not completion.tool_calls:
            final=completion;break
        assistant_calls=[]
        executed=[]
        for call in completion.tool_calls:
            if total_calls>=MAX_TOOL_CALLS:break
            total_calls+=1
            assistant_calls.append({"id":call.id,"type":"function","function":{"name":call.name,"arguments":json.dumps(call.arguments)}})
            result=tools.run(call.name,call.arguments)
            allowed.update((c["path"],c["start_line"],c["end_line"]) for c in result.get("citations",[]))
            executed.append({"role":"tool","tool_call_id":call.id,"name":call.name,"content":_bounded_tool_result(result)})
        if assistant_calls:messages.append({"role":"assistant","content":completion.content,"tool_calls":assistant_calls});messages.extend(executed)
        if total_calls>=MAX_TOOL_CALLS or round_index==MAX_TOOL_ROUNDS-1:
            messages,redacted=sanitize_messages(messages);redacted_count+=redacted
            final=provider.complete(messages,None)
            break
        if not assistant_calls:
            final=completion;break
    if final is None:
        messages,redacted=sanitize_messages(messages);redacted_count+=redacted
        final=provider.complete(messages,None)
    try: payload=json.loads(final.content or "")
    except (json.JSONDecodeError,TypeError) as exc:raise ProviderError("AI provider did not return valid structured JSON") from exc
    if not isinstance(payload,dict):raise ProviderError("AI provider response must be a JSON object")
    security={"screening":"heuristic redaction of retrieved provider context","detected_secret_patterns_redacted":redacted_count,"sensitive_files_excluded":sensitive_file_count(db,repo),"other_repository_content_certified_safe":False}
    if mode=="answer":
        answer=payload.get("answer")
        if not isinstance(answer,str):raise ProviderError("AI provider response is missing an answer")
        raw_citations=payload.get("citations",[])
        citations=[r for r in raw_citations if isinstance(r,dict) and _citation_allowed(r,allowed,db,repo)] if isinstance(raw_citations,list) else []
        citations=unique_refs(citations)
        if not citations:return {"answer":"The indexed repository does not contain enough verified evidence to answer this question.","citations":[],"evidence_found":False,"security":security}
        return {"answer":answer,"citations":citations,"evidence_found":True,"security":security}
    if mode=="plan":
        fields=("relevant_files","patterns","components","tests","risks","sequence")
        output={"summary":str(payload.get("summary",""))[:1500],"relevant_files":[],"patterns":[],"components":[],"tests":[],"risks":[],"sequence":[],"missing_information":[],"evidence_found":False,"security":security}
        for field in fields:
            raw_items=payload.get(field,[])
            if not isinstance(raw_items,list):continue
            for raw in raw_items[:20]:
                if not isinstance(raw,dict):continue
                raw_refs=raw.get("citations",[])
                if not isinstance(raw_refs,list):continue
                refs=unique_refs([ref for ref in raw_refs if isinstance(ref,dict) and _citation_allowed(ref,allowed,db,repo)])
                if not refs:continue
                description=str(raw.get("description",""))[:1200]
                if not description:continue
                confidence=raw.get("confidence") if raw.get("confidence") in {"confirmed","inferred","uncertain"} else "uncertain"
                item={"description":description,"confidence":confidence,"citations":refs}
                if field=="relevant_files":
                    path=str(raw.get("path",""))[:500]
                    symbol=str(raw.get("symbol",""))[:200]
                    if not path or not any(ref["path"]==path for ref in refs):continue
                    if symbol and not any(_symbol_allowed(db,repo,symbol,ref["path"],ref["start_line"],ref["end_line"]) for ref in refs if ref["path"]==path):symbol=""
                    item={"path":path,"symbol":symbol,"description":description,"confidence":confidence,"citations":refs}
                output[field].append(item)
        raw_missing=payload.get("missing_information",[])
        if isinstance(raw_missing,list):output["missing_information"]=[str(item)[:500] for item in raw_missing[:8] if isinstance(item,str) and item.strip()]
        output["evidence_found"]=any(output[field] for field in fields)
        if not output["evidence_found"]:
            output["summary"]="The indexed repository does not contain enough verified evidence to plan this change."
            if not output["missing_information"]:output["missing_information"]=["No relevant files, symbols, or tests were verified in the indexed repository."]
        return output
    if mode=="flow":
        steps=[]
        raw_steps=payload.get("steps",[])
        for raw in (raw_steps[:30] if isinstance(raw_steps,list) else []):
            if not isinstance(raw,dict):continue
            ref={"path":raw.get("file_path"),"start_line":raw.get("start_line"),"end_line":raw.get("end_line")}
            if not _citation_allowed(ref,allowed,db,repo):continue
            if raw.get("confidence") not in {"confirmed","inferred","uncertain"}:continue
            symbol=str(raw.get("symbol",""))[:200]
            if not _symbol_allowed(db,repo,symbol,str(ref["path"]),int(ref["start_line"]),int(ref["end_line"])):continue
            steps.append({"order":len(steps)+1,"title":str(raw.get("title","Step"))[:200],"file_path":str(ref["path"]),"symbol":symbol,"start_line":int(ref["start_line"]),"end_line":int(ref["end_line"]),"explanation":str(raw.get("explanation",""))[:1500],"connection":str(raw.get("connection",""))[:500],"confidence":raw["confidence"]})
        summary=f"Retrieved {len(steps)} evidence-backed flow step(s)." if steps else "Not enough repository evidence was found to verify a feature flow."
        return {"summary":summary,"steps":steps,"evidence_found":bool(steps),"security":security}
    if mode=="missions":
        missions=[]
        raw_missions=payload.get("missions",[])
        for raw in (raw_missions[:3] if isinstance(raw_missions,list) else []):
            if not isinstance(raw,dict):continue
            refs=[]
            for item in raw.get("references",[])[:12]:
                if not isinstance(item,dict):continue
                ref={"path":item.get("path"),"start_line":item.get("start_line"),"end_line":item.get("end_line")}
                symbol=str(item.get("symbol",""))[:200]
                if _citation_allowed(ref,allowed,db,repo) and _symbol_allowed(db,repo,symbol,str(ref.get("path","")),int(ref.get("start_line",0)),int(ref.get("end_line",0))):refs.append({"path":str(ref["path"]),"start_line":int(ref["start_line"]),"end_line":int(ref["end_line"]),"symbol":symbol})
            raw_tasks=raw.get("tasks",[]);raw_hints=raw.get("hints",[])
            tasks=[str(t)[:500] for t in raw_tasks[:8] if isinstance(t,str)] if isinstance(raw_tasks,list) else []
            if not refs or not tasks:continue
            missions.append({"title":str(raw.get("title","Repository mission"))[:200],"objective":str(raw.get("objective",""))[:1000],"difficulty":raw.get("difficulty") if raw.get("difficulty") in {"beginner","intermediate","advanced"} else "beginner","tasks":tasks,"hints":[str(h)[:500] for h in raw_hints[:8] if isinstance(h,str)] if isinstance(raw_hints,list) else [],"references":refs,"completion_condition":str(raw.get("completion_condition","Complete all mission tasks."))[:1000]})
        return {"missions":missions,"security":security}
    raise ProviderError("Unknown agent response mode")

def unique_refs(refs:list[dict])->list[dict]:
    out=[]
    for ref in refs:
        normalized={"path":ref["path"],"start_line":int(ref["start_line"]),"end_line":int(ref["end_line"])}
        if normalized not in out:out.append(normalized)
    return out
