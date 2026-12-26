import { describe, expect, it } from "vitest";
import { makeFileTree, resolveInternalTarget } from "./workspace";

describe("repository file tree",()=>{
  it("groups nested files and sorts folders before files",()=>{
    const tree=makeFileTree([{path:"z.ts",language:"TypeScript",size:2},{path:"src/main.ts",language:"TypeScript",size:4},{path:"README.md",language:"Markdown",size:1}]);
    expect(tree.map(x=>x.name)).toEqual(["src","README.md","z.ts"]);
    expect(tree[0].children[0].file?.path).toBe("src/main.ts");
  });
});

describe("internal dependency target mapping",()=>{
  it("resolves relative modules and extensionless TS imports",()=>{
    expect(resolveInternalTarget("src/index.ts","./utils/format",new Set(["src/utils/format.ts"]))).toBe("src/utils/format.ts");
  });
  it("does not turn external packages into graph nodes",()=>{
    expect(resolveInternalTarget("src/index.ts","react",new Set(["src/index.ts","src/react.ts"]))).toBe("src/react.ts");
    expect(resolveInternalTarget("src/index.ts","react",new Set(["src/index.ts"]))).toBeUndefined();
  });
});
