/**
 * Renders the diet plan text (as written by the AI draft or edited by the doctor):
 *   UPPERCASE lines -> section headings, "• ..." lines -> bullets, "BASED ON: ..." -> a note.
 * Any other text is shown as-is, so a doctor's free-form edits still display fine.
 */
const SECTION_STYLES = {
  "FOODS TO AVOID": "text-red-800",
  LIMIT: "text-amber-800",
  "EAT MORE OF": "text-green-800",
};

export default function DietPlanView({ text }) {
  if (!text || !text.trim()) return null;
  const blocks = [];
  let current = null;

  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    if (line.startsWith("BASED ON:")) {
      blocks.push({ type: "based", text: line.slice(9).trim() });
      current = null;
    } else if (/^[A-Z&][A-Z &/-]{2,}$/.test(line)) {
      current = { type: "section", title: line, items: [] };
      blocks.push(current);
    } else if (line.startsWith("•") || line.startsWith("-")) {
      const item = line.replace(/^[•-]\s*/, "");
      if (!current) {
        current = { type: "section", title: null, items: [] };
        blocks.push(current);
      }
      current.items.push(item);
    } else {
      blocks.push({ type: "text", text: line });
      current = null;
    }
  }

  return (
    <div className="space-y-3">
      {blocks.map((b, i) => {
        if (b.type === "based")
          return (
            <p key={i} className="text-xs text-slate-500">
              <strong>Based on:</strong> {b.text}
            </p>
          );
        if (b.type === "text") return <p key={i}>{b.text}</p>;
        return (
          <div key={i}>
            {b.title && (
              <p className={`text-xs font-bold tracking-wide mb-1 ${SECTION_STYLES[b.title] || "text-blue-900"}`}>
                {b.title.charAt(0) + b.title.slice(1).toLowerCase()}
              </p>
            )}
            <ul className="list-disc pl-5 space-y-0.5">
              {b.items.map((item, j) => {
                const [food, ...why] = item.split(" — ");
                return (
                  <li key={j}>
                    {why.length ? (
                      <>
                        <span className="font-medium text-slate-800">{food}</span>
                        <span className="text-slate-500"> — {why.join(" — ")}</span>
                      </>
                    ) : (
                      item
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
    </div>
  );
}
