import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";
export type SelectProps = ComponentProps<"select">;
export function Select({ className, ...props }: SelectProps) {
  return <select className={cn("h-9 rounded-md border border-border bg-background px-2 text-sm text-foreground",className)} {...props}/>;
}
