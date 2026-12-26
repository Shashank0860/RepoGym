export type IndexedFile={path:string;language:string|null;size:number};
export type FileTreeNode={name:string;path:string;file?:IndexedFile;children:FileTreeNode[]};

export function makeFileTree(files:IndexedFile[]):FileTreeNode[]{
  const root:FileTreeNode={name:"",path:"",children:[]};
  for(const file of files){
    const parts=file.path.split("/");let parent=root;
    parts.forEach((part,index)=>{const path=parts.slice(0,index+1).join("/");let child=parent.children.find(x=>x.name===part);if(!child){child={name:part,path,children:[]};parent.children.push(child)}if(index===parts.length-1)child.file=file;parent=child});
  }
  const sort=(node:FileTreeNode)=>{node.children.sort((a,b)=>Number(Boolean(a.file))-Number(Boolean(b.file))||a.name.localeCompare(b.name));node.children.forEach(sort)};sort(root);return root.children;
}

export function resolveInternalTarget(source:string,target:string,paths:Set<string>):string|undefined{
  const slash=target.replaceAll("\\","/");const candidates:string[]=[];
  if(slash.startsWith(".")){const dir=source.includes("/")?source.slice(0,source.lastIndexOf("/")):"";const stack=[...dir.split("/").filter(Boolean),...slash.split("/")];const normalized:string[]=[];for(const part of stack){if(!part||part===".")continue;if(part==="..")normalized.pop();else normalized.push(part)}candidates.push(normalized.join("/"))}
  else{candidates.push(slash.replaceAll(".","/"));candidates.push(slash)}
  for(const base of [...candidates])for(const ext of [".py",".js",".jsx",".ts",".tsx","/index.js","/index.ts","/__init__.py"])candidates.push(base+ext);
  for(const candidate of candidates){if(paths.has(candidate))return candidate;const suffix=`/${candidate}`;const match=[...paths].find(path=>path.endsWith(suffix));if(match)return match}
  return undefined;
}
