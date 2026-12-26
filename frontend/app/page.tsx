"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import type { ChangeEvent, FormEvent } from "react";
import { ArrowUpRight, Box, Check, Clock3, CloudUpload, FolderGit2, Github, Search, Sparkles } from "lucide-react";

const API=process.env.NEXT_PUBLIC_API_URL||"http://localhost:8000";
type Repo={id:string;name:string;source:string;source_url?:string|null;status:string;technologies:string[];overview:Record<string,number>;created_at?:string};

export default function Home(){
  const [repos,setRepos]=useState<Repo[]>([]);const [url,setUrl]=useState("");const [busy,setBusy]=useState(false);const [loading,setLoading]=useState(true);const [error,setError]=useState("");const [filter,setFilter]=useState("");
  const refresh=useCallback(async()=>{try{const r=await fetch(`${API}/api/repositories`);if(!r.ok)throw new Error("Could not load repositories");setRepos(await r.json());setError("")}catch(e){setError(e instanceof Error?e.message:"Backend unavailable")}finally{setLoading(false)}},[]);
  useEffect(()=>{const initial=setTimeout(()=>{void refresh()},0);const t=setInterval(()=>{void refresh()},5000);return()=>{clearTimeout(initial);clearInterval(t)}},[refresh]);
  async function importRepo(e:FormEvent){e.preventDefault();setBusy(true);setError("");try{const r=await fetch(`${API}/api/repositories/import`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({url})});const d=await r.json();if(!r.ok)throw new Error(d.detail||"Import failed");setUrl("");await refresh()}catch(x){setError(x instanceof Error?x.message:"Import failed")}finally{setBusy(false)}}
  async function upload(e:ChangeEvent<HTMLInputElement>){const file=e.target.files?.[0];if(!file)return;const form=new FormData();form.append("file",file);setBusy(true);setError("");try{const r=await fetch(`${API}/api/repositories/upload`,{method:"POST",body:form});const d=await r.json();if(!r.ok)throw new Error(d.detail||"Upload failed");await refresh()}catch(x){setError(x instanceof Error?x.message:"Upload failed")}finally{setBusy(false);e.target.value=""}}
  const visible=repos.filter(r=>r.name.toLowerCase().includes(filter.toLowerCase()));
  const ready=repos.filter(r=>r.status==="ready").length;const processing=repos.filter(r=>r.status==="queued"||r.status==="analyzing").length;
  return <div className="app-frame">
    <aside className="app-rail"><Link href="/" className="logo-mark" aria-label="RepoGym home"><Box size={19}/></Link><div className="rail-rule"/><span className="rail-current"><FolderGit2 size={18}/></span></aside>
    <main className="dashboard-main">
      <header className="page-header"><div><div className="eyebrow">REPOGYM / WORKSPACE</div><h1>Repository library</h1></div><span className="header-note"><Sparkles size={15}/> Understand unfamiliar code faster</span></header>
      <section className="welcome-row"><div><h2>Your codebase, made navigable.</h2><p>Import a repository to explore its structure, trace behavior, and learn how the pieces fit together.</p></div><div className="welcome-symbol" aria-hidden="true"><span>R</span><i/><i/><i/></div></section>
      <section className="import-panel" aria-labelledby="import-title"><div className="section-heading"><div><div className="eyebrow">GET STARTED</div><h2 id="import-title">Import a repository</h2></div><span className="muted small">Public GitHub repository or local ZIP</span></div><div className="import-controls"><form className="github-import" onSubmit={importRepo}><label htmlFor="github-url">GitHub URL</label><div className="input-action"><Github size={17}/><input id="github-url" type="url" placeholder="https://github.com/owner/repository" value={url} onChange={e=>setUrl(e.target.value)} required/><button className="button primary" disabled={busy}>{busy?"Importing…":"Import repository"}<ArrowUpRight size={15}/></button></div></form><div className="import-divider"><span>or</span></div><label className="button secondary upload-button"><CloudUpload size={17}/><span>Choose ZIP file</span><input type="file" accept=".zip,application/zip" onChange={upload} hidden/></label></div>{error&&<p role="alert" className="inline-alert">{error}</p>}</section>
      <section className="library-section"><div className="section-heading library-heading"><div><div className="eyebrow">YOUR PROJECTS</div><h2>Recent repositories</h2></div><label className="search-field"><Search size={16}/><input aria-label="Search repositories" placeholder="Filter repositories" value={filter} onChange={e=>setFilter(e.target.value)}/></label></div>
        {!loading&&!error&&repos.length>0&&<div className="repo-summary"><span><b>{repos.length}</b> repositories</span><span><i className="status-dot ready-dot"/> {ready} ready</span>{processing>0&&<span><i className="status-dot running-dot"/> {processing} processing</span>}</div>}
        {loading?<div className="loading-panel" role="status"><span className="spinner"/> Loading repositories…</div>:error&&repos.length===0?<div className="state-panel error-panel"><div className="state-icon">!</div><h3>Couldn’t reach the RepoGym API</h3><p>{error}</p><button className="button secondary" onClick={()=>{setLoading(true);refresh()}}>Try again</button></div>:repos.length===0?<div className="state-panel"><div className="state-icon"><FolderGit2 size={22}/></div><h3>Your repository library is empty</h3><p>Import a public GitHub project or upload a ZIP to start exploring its files and architecture.</p></div>:visible.length===0?<div className="state-panel"><p>No repositories match “{filter}”.</p></div>:<div className="repo-list">{visible.map(repo=><RepositoryRow repo={repo} key={repo.id}/>)}</div>}
      </section>
      <footer className="page-footer"><span>RepoGym</span><span>Repository analysis is static. Imported code is never executed.</span></footer>
    </main>
  </div>;
}

function RepositoryRow({repo}:{repo:Repo}){
  const status=repo.status;const count=repo.overview?.file_count;const symbolCount=repo.overview?.symbol_count;
  return <Link className="repo-row" href={`/repositories/${repo.id}`}><div className="repo-avatar"><FolderGit2 size={19}/></div><div className="repo-primary"><div className="repo-name-line"><strong>{repo.name}</strong><Status status={status}/></div><div className="repo-metadata"><span>{repo.source==="github"?<Github size={13}/>:<CloudUpload size={13}/>} {repo.source==="github"?"GitHub import":"ZIP upload"}</span>{typeof count==="number"&&<span>{count} files</span>}{typeof symbolCount==="number"&&<span>{symbolCount} symbols</span>}</div><div className="technology-list">{(repo.technologies||[]).slice(0,5).map(t=><span key={t}>{t}</span>)}</div></div><div className="repo-time">{repo.created_at&&<><Clock3 size={13}/>{relativeTime(repo.created_at)}</>}</div><ArrowUpRight className="row-arrow" size={18}/></Link>
}
function Status({status}:{status:string}){const icon=status==="ready"?<Check size={12}/>:<span className={status==="failed"?"status-dot failed-dot":"status-dot running-dot"}/>;return <span className={`status-pill ${status}`}>{icon}{status}</span>}
function relativeTime(value:string){const time=Date.parse(value);if(!Number.isFinite(time))return "";const diff=Math.max(0,Date.now()-time);if(diff<60_000)return "just now";if(diff<3_600_000)return `${Math.floor(diff/60_000)}m ago`;if(diff<86_400_000)return `${Math.floor(diff/3_600_000)}h ago`;return `${Math.floor(diff/86_400_000)}d ago`}
