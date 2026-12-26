import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import type { AnchorHTMLAttributes, PropsWithChildren, ReactNode } from "react";

vi.mock("next/navigation",()=>({useParams:()=>({id:"repo-1"})}));
vi.mock("next/link",()=>({default:({href,children,...props}:AnchorHTMLAttributes<HTMLAnchorElement>&{href:string})=><a href={href} {...props}>{children}</a>}));
vi.mock("react-syntax-highlighter",()=>({Prism:({children}:PropsWithChildren<Record<string,unknown>>)=><pre data-testid="source-code">{children}</pre>}));
vi.mock("react-syntax-highlighter/dist/esm/styles/prism",()=>({oneDark:{}}));
vi.mock("@xyflow/react",()=>({
  ReactFlow:({nodes,edges,onNodeClick,children}:{nodes:{id:string;data:{label:string}}[];edges:{id:string}[];onNodeClick?:(event:unknown,node:{id:string;data:{label:string}})=>void;children?:ReactNode})=><div data-testid="architecture-graph" data-edges={edges.length}>{nodes.map(node=><button key={node.id} onClick={()=>onNodeClick?.({},node)}>{node.data.label}</button>)}{children}</div>,
  Background:()=>null,Controls:()=>null,MiniMap:()=>null,Handle:()=>null,Position:{Left:"left",Right:"right"}
}));
import Workspace from "./page";

afterEach(()=>{cleanup();vi.unstubAllGlobals()});
beforeEach(()=>{Element.prototype.scrollIntoView=vi.fn()});
const response=(data:unknown,status=200)=>({ok:status>=200&&status<300,status,json:async()=>data});
const repo={id:"repo-1",name:"fixture/repo",source:"zip",status:"ready",technologies:["TypeScript"],overview:{file_count:2,symbol_count:1,entry_points:["src/index.ts"],top_level_directories:["src"],frameworks:[],package_managers:["npm"]}};
const files=[{path:"src/index.ts",language:"TypeScript",size:90},{path:"src/helper.ts",language:"TypeScript",size:30}];
const symbols=[{name:"greet",kind:"function",file_path:"src/index.ts",start_line:1,end_line:3}];
function fetchFor({mentorStatus=200,trace,plannerStatus=200,plan,missions=[]}:{mentorStatus?:number;trace?:unknown;plannerStatus?:number;plan?:unknown;missions?:unknown[]}={}){
  return vi.fn(async(input:RequestInfo|URL,init?:RequestInit)=>{
    const url=String(input);if(url.endsWith("/api/repositories/repo-1"))return response(repo);if(url.endsWith("/files"))return response(files);if(url.endsWith("/symbols"))return response(symbols);if(url.endsWith("/dependencies"))return response([{source_path:"src/index.ts",target:"./helper",relation:"imports",confidence:"confirmed"}]);if(url.includes("/files/content"))return response({content:"export function greet() {\n  return 'hi';\n}"});if(url.endsWith("/missions")&&init?.method!=="POST")return response(missions);if(url.includes("/mentor/ask"))return response({detail:"AI is not configured. Set REPOGYM_AI_ENDPOINT, REPOGYM_AI_MODEL, and REPOGYM_AI_API_KEY."},mentorStatus);if(url.endsWith("/trace"))return response(trace||{summary:"One verified step.",evidence_found:true,steps:[{order:1,title:"Greeting",file_path:"src/index.ts",symbol:"greet",start_line:1,end_line:3,explanation:"Returns a greeting.",connection:"",confidence:"confirmed"}]});if(url.endsWith("/plan"))return response(plannerStatus>=400?{detail:"AI is not configured. Set REPOGYM_AI_ENDPOINT, REPOGYM_AI_MODEL, and REPOGYM_AI_API_KEY."}:plan||{summary:"Follow the existing greeting pattern.",evidence_found:true,relevant_files:[{path:"src/index.ts",symbol:"greet",description:"Existing exported function.",confidence:"confirmed",citations:[{path:"src/index.ts",start_line:1,end_line:3}]}],patterns:[],components:[],tests:[],risks:[{description:"Keep the existing export behavior.",confidence:"inferred",citations:[{path:"src/index.ts",start_line:1,end_line:3}]}],sequence:[],missing_information:["The desired greeting format is unspecified."]},plannerStatus);if(url.includes("/progress")){const body=JSON.parse(String(init?.body));return response({id:"m1",title:"Read greet",objective:"Learn greet",difficulty:"beginner",tasks:["Open greet"],hints:[],references:[],completed_tasks:body.completed_tasks,status:body.completed_tasks.length?"completed":"active"})}return response({missions:[],security:{detected_secret_patterns_redacted:0,sensitive_files_excluded:0}})
  });
}

describe("repository workspace",()=>{
  it("navigates to files and opens a source file",async()=>{
    const fetch=fetchFor();vi.stubGlobal("fetch",fetch);render(<Workspace/>);
    expect(await screen.findByRole("heading",{name:"fixture/repo"})).toBeTruthy();fireEvent.click(screen.getByRole("button",{name:"Files"}));fireEvent.click(await screen.findByRole("button",{name:"index.ts"}));
    expect(await screen.findByTestId("source-code")).toHaveTextContent("export function greet");
  });
  it("renders an interactive architecture graph and opens a selected file",async()=>{
    vi.stubGlobal("fetch",fetchFor());render(<Workspace/>);await screen.findByRole("heading",{name:"fixture/repo"});fireEvent.click(screen.getByRole("button",{name:"Architecture"}));
    const graph=await screen.findByTestId("architecture-graph");expect(graph.getAttribute("data-edges")).toBe("3");fireEvent.click(screen.getByRole("button",{name:"index.ts"}));
    expect(await screen.findByTestId("source-code")).toBeTruthy();
  });
  it("shows the explicit provider-unavailable message",async()=>{
    const fetch=fetchFor({mentorStatus:503});vi.stubGlobal("fetch",fetch);render(<Workspace/>);await screen.findByRole("heading",{name:"fixture/repo"});fireEvent.click(screen.getByRole("button",{name:/AI Mentor/}));fireEvent.change(screen.getByRole("textbox",{name:"Question for repository mentor"}),{target:{value:"How does greet work?"}});fireEvent.click(screen.getByRole("button",{name:"Send"}));
    await waitFor(()=>expect(fetch.mock.calls.some(([url])=>String(url).includes("mentor/ask"))).toBe(true));
    expect(await screen.findByText(/AI mentor is unavailable because the backend has no provider configured/)).toBeTruthy();
    expect(document.body.textContent).toMatch(/content not flagged is not verified safe/i);
  });
  it("renders a traced result and navigates through its citation",async()=>{
    vi.stubGlobal("fetch",fetchFor());render(<Workspace/>);await screen.findByRole("heading",{name:"fixture/repo"});fireEvent.click(screen.getByRole("button",{name:"Feature Tracer"}));fireEvent.change(screen.getByRole("textbox",{name:"Feature or concept"}),{target:{value:"Greeting"}});fireEvent.click(screen.getByRole("button",{name:"Trace feature"}));fireEvent.click(await screen.findByRole("button",{name:/src\/index.ts.*L1–3/}));
    expect(await screen.findByTestId("source-code")).toBeTruthy();expect(screen.getByText(/Opened from citation/)).toBeTruthy();
  });
  it("renders a grounded change plan and opens cited source",async()=>{
    const fetch=fetchFor();vi.stubGlobal("fetch",fetch);render(<Workspace/>);await screen.findByRole("heading",{name:"fixture/repo"});fireEvent.click(screen.getByRole("button",{name:"First-Change Planner"}));fireEvent.change(screen.getByRole("textbox",{name:"Proposed change"}),{target:{value:"Add greeting localization"}});fireEvent.click(screen.getByRole("button",{name:"Build plan"}));
    expect(await screen.findByText("Follow the existing greeting pattern.")).toBeTruthy();expect(screen.getByText("inferred")).toBeTruthy();fireEvent.click(screen.getAllByRole("button",{name:/src\/index.ts.*L1–3/})[0]);expect(await screen.findByTestId("source-code")).toBeTruthy();expect(fetch.mock.calls.some(([url,init])=>String(url).endsWith("/plan")&&init?.method==="POST")).toBe(true);
  });
  it("shows planner provider errors without losing the form",async()=>{
    vi.stubGlobal("fetch",fetchFor({plannerStatus:503}));render(<Workspace/>);await screen.findByRole("heading",{name:"fixture/repo"});fireEvent.click(screen.getByRole("button",{name:"First-Change Planner"}));fireEvent.change(screen.getByRole("textbox",{name:"Proposed change"}),{target:{value:"Add password reset"}});fireEvent.click(screen.getByRole("button",{name:"Build plan"}));expect(await screen.findByText(/planner needs an AI provider/i)).toBeTruthy();expect(screen.getByRole("textbox",{name:"Proposed change"})).toBeTruthy();
  });
  it("persists mission progress through the backend",async()=>{
    const fetch=fetchFor({missions:[{id:"m1",title:"Read greet",objective:"Learn greet",difficulty:"beginner",tasks:["Open greet"],hints:[],references:[],completed_tasks:[],status:"active"}]});vi.stubGlobal("fetch",fetch);render(<Workspace/>);await screen.findByRole("heading",{name:"fixture/repo"});fireEvent.click(screen.getByRole("button",{name:"Learning Missions"}));fireEvent.click(await screen.findByRole("checkbox"));
    await waitFor(()=>expect(fetch.mock.calls.some(([,init])=>init?.method==="PATCH")).toBe(true));expect(await screen.findByText("completed")).toBeTruthy();
  });
});
