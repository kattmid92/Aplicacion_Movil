import { Badge } from "@/components/ui/badge";

export function ScorePrediction({ locked = false }: { locked?: boolean }) {
  const scores = [
    ["1-0", "12.8%"],
    ["2-1", "10.4%"],
    ["1-1", "9.7%"],
    ["2-0", "8.9%"],
    ["0-0", "7.8%"],
  ];
  if (locked) return <Badge>Marcador exacto disponible en PRO</Badge>;
  return (
    <div className="grid grid-cols-5 gap-2">
      {scores.map(([score, prob]) => (
        <div key={score} className="rounded-md bg-slate-800 p-3 text-center">
          <div className="font-mono text-lg font-bold text-white">{score}</div>
          <div className="text-xs text-slate-400">{prob}</div>
        </div>
      ))}
    </div>
  );
}
