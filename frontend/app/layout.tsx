import "./globals.css";
import "@xyflow/react/dist/style.css";
import type { Metadata } from "next";
import type { ReactNode } from "react";
export const metadata: Metadata={title:"RepoGym — Understand any codebase",description:"A focused workspace for learning unfamiliar repositories."};
export default function Layout({children}:{children:ReactNode}){return <html lang="en"><body>{children}</body></html>}
