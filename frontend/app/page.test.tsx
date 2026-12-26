import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import Home from "./page";

afterEach(()=>{cleanup();vi.unstubAllGlobals()});
const response=(data:unknown,status=200)=>({ok:status>=200&&status<300,status,json:async()=>data});

describe("repository dashboard",()=>{
  it("loads real repository rows from the API",async()=>{
    vi.stubGlobal("fetch",vi.fn().mockResolvedValue(response([{id:"r1",name:"team/project",source:"github",status:"ready",technologies:["Python"],overview:{file_count:12,symbol_count:8}}])));
    render(<Home/>);
    expect(await screen.findByText("team/project")).toBeTruthy();
    expect(screen.getByText("12 files")).toBeTruthy();
  });
  it("shows an empty state when the repository library is empty",async()=>{
    vi.stubGlobal("fetch",vi.fn().mockResolvedValue(response([])));
    render(<Home/>);
    expect(await screen.findByText("Your repository library is empty")).toBeTruthy();
  });
  it("shows API failure and retry affordance",async()=>{
    vi.stubGlobal("fetch",vi.fn().mockRejectedValue(new Error("offline")));
    render(<Home/>);
    expect(await screen.findByText("Couldn’t reach the RepoGym API")).toBeTruthy();
    expect(screen.getByRole("button",{name:"Try again"})).toBeTruthy();
  });
});
