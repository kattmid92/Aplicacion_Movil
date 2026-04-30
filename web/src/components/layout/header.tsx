import { Button } from "@/components/ui/button";

export function Header({ title }: { title: string }) {
  return (
    <header className="sticky top-0 z-10 border-b border-slate-800 bg-slate-950/90 px-4 py-3 backdrop-blur lg:px-8">
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-lg font-bold text-white">{title}</h1>
        <div className="flex items-center gap-2">
          <Button href="/dashboard/value-picks" variant="secondary">Value picks</Button>
          <Button href="/login">Entrar</Button>
        </div>
      </div>
    </header>
  );
}
