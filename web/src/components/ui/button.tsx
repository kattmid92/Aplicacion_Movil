import Link from "next/link";
import type { ReactNode } from "react";

type Props = {
  href?: string;
  children: ReactNode;
  variant?: "primary" | "secondary" | "ghost";
  className?: string;
};

const styles = {
  primary: "bg-emerald-500 text-slate-950 hover:bg-emerald-400",
  secondary: "bg-slate-800 text-white ring-1 ring-slate-700 hover:bg-slate-700",
  ghost: "text-slate-200 hover:bg-slate-800",
};

export function Button({ href, children, variant = "primary", className = "" }: Props) {
  const cls = `inline-flex h-10 items-center justify-center gap-2 rounded-md px-4 text-sm font-semibold transition ${styles[variant]} ${className}`;
  if (href) return <Link href={href} className={cls}>{children}</Link>;
  return <button className={cls}>{children}</button>;
}
