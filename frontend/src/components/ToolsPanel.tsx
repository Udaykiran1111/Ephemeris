import { useState } from "react";
import { fetchLookangles, OverheadObject } from "../api";

export default function ToolsPanel() {
  // Look-angle inputs
  const [lat, setLat] = useState("37.7749");
  const [lon, setLon] = useState("-122.4194");
  const [minElevation, setMinElevation] = useState("10.0");
  const [lookangles, setLookangles] = useState<OverheadObject[]>([]);
  const [searching, setSearching] = useState(false);

  // PDF report settings
  const [pdfHours, setPdfHours] = useState(24);
  const [downloading, setDownloading] = useState(false);

  async function handleFindOverhead(e: React.FormEvent) {
    e.preventDefault();
    const latNum = parseFloat(lat);
    const lonNum = parseFloat(lon);
    const elevNum = parseFloat(minElevation);
    if (isNaN(latNum) || isNaN(lonNum) || isNaN(elevNum)) return;
    setSearching(true);
    try {
      const data = await fetchLookangles(latNum, lonNum, elevNum);
      setLookangles(data);
    } catch (err) {
      alert("Failed to trace overhead objects");
    } finally {
      setSearching(false);
    }
  }

  async function handleDownloadPdf() {
    setDownloading(true);
    try {
      const token = localStorage.getItem("ephemeris_token");
      const API_BASE = import.meta.env.VITE_API_URL || "/api";

      const res = await fetch(`${API_BASE}/reports/situation?hours=${pdfHours}`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) throw new Error("Verification failed");
      const blob = await res.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `ephemeris_situation_${pdfHours}h.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      alert("PDF generation failed. Ensure WeasyPrint is installed on the host.");
    } finally {
      setDownloading(false);
    }
  }

  return (
    <div className="flex flex-col h-full text-xs font-mono space-y-5">
      {/* Title */}
      <div className="flex justify-between items-center pb-2 border-b border-white/15">
        <h3 className="text-sm font-semibold tracking-wider uppercase text-white">Diagnostic & Analysis Tools</h3>
      </div>

      {/* PDF SITUATION REPORT */}
      <div className="bg-[#0b0e14]/60 border border-white/10 p-4 rounded-sm space-y-3">
        <div className="flex justify-between items-center">
          <h4 className="text-white font-bold uppercase text-[10px] tracking-wider">Compile Situational PDF Report</h4>
          <span className="text-[9px] text-gray-500 font-mono">EXECUTIVE AUDIT</span>
        </div>
        <p className="text-[10px] text-gray-400 font-light">
          Compiles active tracking registries, anomaly warnings (Decays / Maneuvers), and ongoing incident logs from the last N-hours into an exportable audit PDF.
        </p>
        <div className="flex items-center gap-4 pt-1">
          <div className="flex-1 flex items-center gap-2">
            <span className="text-gray-500 text-[10px]">LOOKBACK:</span>
            <input 
              type="range" 
              min="1" 
              max="168" 
              value={pdfHours}
              onChange={(e) => setPdfHours(parseInt(e.target.value))}
              className="flex-grow accent-white cursor-pointer"
            />
            <span className="text-white font-bold text-[10px]">{pdfHours}h</span>
          </div>
          <button
            onClick={handleDownloadPdf}
            disabled={downloading}
            className="bg-white/10 hover:bg-white/20 disabled:bg-black border border-white/20 text-white px-3 py-1 text-[10px] font-bold uppercase tracking-wider transition-colors shrink-0 rounded-sm"
          >
            {downloading ? "COMPILING PDF..." : "EXPORT PDF"}
          </button>
        </div>
      </div>

      {/* GROUND LOOK ANGLE SCANNER */}
      <div className="bg-[#0b0e14]/60 border border-white/5 p-4 rounded-sm space-y-3 flex-grow flex flex-col">
        <h4 className="text-white font-bold uppercase text-[10px] tracking-wider text-emerald-400">Ground Observer Overhead Scanner</h4>
        <p className="text-[10px] text-gray-400 font-light">
          Input geographic coordinates to calculate azimuth, elevation, and range matrices for satellites currently rising over the observer's horizon.
        </p>

        <form onSubmit={handleFindOverhead} className="grid grid-cols-3 gap-2">
          <div>
            <label className="text-[8px] text-gray-500 block uppercase mb-1">Obs Lat (°N)</label>
            <input 
              type="text" 
              value={lat} 
              onChange={(e) => setLat(e.target.value)}
              className="w-full bg-black/60 border border-white/10 rounded px-2 py-1 text-white focus:outline-none"
            />
          </div>
          <div>
            <label className="text-[8px] text-gray-500 block uppercase mb-1">Obs Lon (°E)</label>
            <input 
              type="text" 
              value={lon} 
              onChange={(e) => setLon(e.target.value)}
              className="w-full bg-black/60 border border-white/10 rounded px-2 py-1 text-white focus:outline-none"
            />
          </div>
          <div>
            <label className="text-[8px] text-gray-500 block uppercase mb-1">Min Elev (°)</label>
            <input 
              type="text" 
              value={minElevation} 
              onChange={(e) => setMinElevation(e.target.value)}
              className="w-full bg-black/60 border border-white/10 rounded px-2 py-1 text-white focus:outline-none border-dashed"
            />
          </div>
          <button 
            type="submit" 
            disabled={searching}
            className="col-span-3 bg-emerald-800 disabled:bg-emerald-950 text-white py-1 font-bold uppercase hover:bg-emerald-700 transition-colors mt-2"
          >
            {searching ? "PROPAGATING ORBITS..." : "CALCULATE PASSES"}
          </button>
        </form>

        {/* Results list */}
        <div className="flex-grow overflow-y-auto max-h-[22vh] border-t border-white/5 mt-3 pt-2">
          {lookangles.length === 0 ? (
            <div className="text-gray-600 text-center py-4">No active satellite passes computed.</div>
          ) : (
            <table className="w-full text-left border-collapse text-[10px]">
              <thead>
                <tr className="text-gray-500 uppercase border-b border-white/5">
                  <th className="py-1">Satellite Name</th>
                  <th className="py-1">Elev (°)</th>
                  <th className="py-1">Az (°)</th>
                  <th className="py-1">Range (km)</th>
                </tr>
              </thead>
              <tbody>
                {lookangles.map((lh, idx) => (
                  <tr key={idx} className="hover:bg-white/5 border-b border-white/5">
                    <td className="py-1 font-bold text-white max-w-[120px] truncate">{lh.name}</td>
                    <td className="py-1 text-emerald-400">{lh.elevation_deg.toFixed(1)}°</td>
                    <td className="py-1 text-gray-300">{lh.azimuth_deg.toFixed(1)}°</td>
                    <td className="py-1 text-gray-400">{lh.range_km.toFixed(0)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  );
}
