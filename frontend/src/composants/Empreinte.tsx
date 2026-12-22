/** Une empreinte rendue visible : 64 cases, une par caractère. Un pixel changé les change presque toutes. */
export default function Empreinte({ valeur, reference, grande }: { valeur: string; reference?: string; grande?: boolean }) {
  return (
    <svg className={`empreinte ${grande ? "grande" : ""}`} viewBox="0 0 16 4" role="img" shapeRendering="crispEdges"
      aria-label={`Empreinte ${valeur.slice(0, 8)}…`}>
      {[...valeur].map((c, i) => (
        <rect key={i} x={i % 16} y={Math.floor(i / 16)} width={1} height={1} opacity={0.12 + (parseInt(c, 16) / 15) * 0.88}
          className={reference && reference[i] !== c ? "differe" : ""} />
      ))}
    </svg>
  );
}

export const Hachage = ({ valeur }: { valeur: string }) => <code className="hachage">{valeur}</code>;
