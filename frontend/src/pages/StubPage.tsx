import BrandMark from "../components/BrandMark";
import { Link } from "react-router-dom";
import { ReactNode } from "react";

export default function StubPage({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="bg-ink text-white min-h-screen px-8 py-16">
      <div className="max-w-2xl mx-auto">
        <Link to="/" className="mb-10 flex items-center gap-2 w-fit" aria-label="Ephemeris home">
          

          <BrandMark size={22} withWordmark />
        </Link>
        <Link to="/" className="text-muted text-sm hover:text-white">&larr; Back home</Link>
        <h1 className="text-3xl font-bold mt-6 mb-6">{title}</h1>
        <div className="text-muted space-y-4 text-sm leading-relaxed">{children}</div>
      </div>
    </div>
  );
}