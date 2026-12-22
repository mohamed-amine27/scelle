import { useEffect, useRef, type ReactNode } from "react";

export function Fenetre({ titre, onFermer, children }: { titre: string; onFermer: () => void; children: ReactNode }) {
  const boite = useRef<HTMLDialogElement>(null);
  useEffect(() => { if (!boite.current?.open) boite.current?.showModal(); }, []);
  return (
    <dialog ref={boite} onClose={onFermer} aria-label={titre}><h2>{titre}</h2>{children}</dialog>
  );
}

export interface Question { titre: string; texte: string; action: string; danger?: boolean; faire: () => void }
export default function Confirmation({ question, onFermer }: { question: Question; onFermer: () => void }) {
  return (
    <Fenetre titre={question.titre} onFermer={onFermer}>
      <p>{question.texte}</p>
      <div className="actions">
        <button onClick={onFermer}>Annuler</button>
        <button className={question.danger ? "danger" : "principal"} onClick={() => { onFermer(); question.faire(); }}>{question.action}</button>
      </div>
    </Fenetre>
  );
}
