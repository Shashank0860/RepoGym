import React from "react";

export function greet(name: string): string {
  return `Hello, ${name}`;
}

export class Greeter {
  render(name: string) {
    return React.createElement("p", null, greet(name));
  }
}
