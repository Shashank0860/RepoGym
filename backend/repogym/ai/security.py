import re
from pathlib import PurePosixPath
from sqlalchemy.orm import Session
from ..models import RepositoryFile,Repository

SENSITIVE_NAMES={"credentials","credentials.json","secrets","secrets.json",".npmrc",".pypirc",".netrc","id_rsa","id_ed25519","known_hosts","service-account.json","application_default_credentials.json"}
SENSITIVE_SUFFIXES={".pem",".key",".p12",".pfx",".p7b",".p7c",".jks",".keystore",".ppk"}
SENSITIVE_DIRS={".ssh",".aws",".azure",".gcloud","credentials","secrets","private_keys"}

def is_sensitive_path(path:str)->bool:
    p=PurePosixPath(path.replace("\\","/"));parts=[x.lower() for x in p.parts];name=parts[-1] if parts else ""
    env_like=name.startswith(".env") and name not in {".env.example",".env.sample",".env.template"}
    stem=PurePosixPath(name).stem
    sensitive_stem=stem.startswith(("credential","secret","private_key","id_rsa","id_ed25519","service-account","firebase-adminsdk"))
    return env_like or name in SENSITIVE_NAMES or sensitive_stem or PurePosixPath(name).suffix.lower() in SENSITIVE_SUFFIXES or any(x in SENSITIVE_DIRS for x in parts[:-1])

def sensitive_file_count(db:Session,repo:Repository)->int:
    return sum(1 for (path,) in db.query(RepositoryFile.path).filter_by(repository_id=repo.id).all() if is_sensitive_path(path))

_patterns=[
    (re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"),"[REDACTED PRIVATE KEY]"),
    (re.compile(r"(?i)\b(?:sk_live|sk_test|rk_live|rk_test)_[A-Za-z0-9]{12,}\b"),"[REDACTED TOKEN]"),
    (re.compile(r"\b(?:gh[pousr]|github_pat)_[A-Za-z0-9_]{20,}\b"),"[REDACTED TOKEN]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"),"[REDACTED TOKEN]"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"),"[REDACTED TOKEN]"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{12,}\b"),"[REDACTED TOKEN]"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{12,}={0,2}"),"Bearer [REDACTED TOKEN]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),"[REDACTED TOKEN]"),
    (re.compile(r"(?i)\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://[^\s:/]+:[^\s@]+@[^\s]+"),"[REDACTED CONNECTION STRING]"),
    (re.compile(r"(?i)\b(api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|password|passwd|secret|private[_-]?key)\b(\s*[:=]\s*)(['\"]?)([^\s'\"`,;]{3,})(['\"]?)"),r"\1\2[REDACTED]"),
]

def redact_text(value:str)->tuple[str,int]:
    count=0
    for pattern,replacement in _patterns:
        value,n=pattern.subn(replacement,value);count+=n
    return value,count

def _redact_nested(value):
    if isinstance(value,str):return redact_text(value)
    if isinstance(value,list):
        output=[];count=0
        for item in value:
            redacted,n=_redact_nested(item);output.append(redacted);count+=n
        return output,count
    if isinstance(value,dict):
        output={};count=0
        for key,item in value.items():
            redacted,n=_redact_nested(item);output[key]=redacted;count+=n
        return output,count
    return value,0

def sanitize_messages(messages:list[dict])->tuple[list[dict],int]:
    safe,count=_redact_nested(messages)
    return safe,count
