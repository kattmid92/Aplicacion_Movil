import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "FutbolIA",
  description: "Predicciones de futbol con modelos estadisticos, ML y value picks.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="es">
      <body>{children}</body>
    </html>
  );
}
