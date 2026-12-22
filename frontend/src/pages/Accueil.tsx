import { useEffect, useRef, useState, type MouseEvent } from "react";
import { Link } from "react-router-dom";
import { Marque } from "../App";
import Empreinte, { Hachage } from "../composants/Empreinte";
import { empreinte, useTitre } from "../outils";
import { BoutonEssai } from "../composants/Essai";
import { SiAInstaller } from "./Installation";
import { Pied } from "./Legal";

const L = 24, H = 16;

/** Petite scène dessinée pixel par pixel : un mur, une fenêtre, des taches d'humidité. */
function scene(): Uint8ClampedArray<ArrayBuffer> {
  const pixels = new Uint8ClampedArray(L * H * 4);
  for (let y = 0; y < H; y++) for (let x = 0; x < L; x++) {
    const fenetre = x >= 16 && x < 22 && y >= 2 && y < 9;
    const cadre = fenetre && (x === 16 || x === 21 || y === 2 || y === 8 || x === 19);
    const tache = (x - 6) ** 2 + (y - 5) ** 2 < 13 || (x - 10) ** 2 + (y - 8) ** 2 < 5;
    const bruit = ((x * 7 + y * 13) % 5) * 2;
    const [r, v, b] = cadre ? [92, 108, 102] : fenetre ? [176, 208, 222] : y >= 13 ? [150, 128, 102]
      : tache ? [112 + bruit, 126 + bruit, 104] : [222 - bruit, 226 - bruit, 218];
    pixels.set([r, v, b, 255], (y * L + x) * 4);
  }
  return pixels;
}

export default function Accueil({ connecte }: { connecte: boolean }) {
  useTitre("");
  const toile = useRef<HTMLCanvasElement>(null);
  const pixels = useRef(scene());
  const [original, setOriginal] = useState("");
  const [actuelle, setActuelle] = useState("");
  const [changes, setChanges] = useState(0);
  const [point, setPoint] = useState<[number, number]>([0, 0]);

  async function dessiner() {
    toile.current?.getContext("2d")?.putImageData(new ImageData(pixels.current, L, H), 0, 0);
    const valeur = await empreinte(pixels.current.slice().buffer);
    setActuelle(valeur);
    setOriginal((o) => o || valeur);
  }
  useEffect(() => { void dessiner(); }, []);

  function modifier(x: number, y: number) {
    const i = (y * L + x) * 4;
    const avant = pixels.current[i];
    pixels.current[i] = avant > 250 ? avant - 1 : avant + 1; // une nuance, invisible à l'œil
    setPoint([x, y]);
    setChanges((n) => n + 1);
    void dessiner();
  }
  function cliquer(e: MouseEvent<HTMLCanvasElement>) {
    const zone = e.currentTarget.getBoundingClientRect();
    modifier(Math.min(L - 1, Math.floor(((e.clientX - zone.left) / zone.width) * L)),
      Math.min(H - 1, Math.floor(((e.clientY - zone.top) / zone.height) * H)));
  }
  const intact = original === actuelle;
  const differents = [...actuelle].filter((c, i) => c !== original[i]).length;

  return (
    <div className="accueil">
      <SiAInstaller />
      <header className="barre"><Marque />
        <nav aria-label="Accès"><Link to="/delais">Calculer un délai</Link><Link to="/verifier">Vérifier un fichier</Link>
          {connecte ? <Link className="bouton principal" to="/dossiers">Mes dossiers</Link>
            : <><Link to="/connexion">Se connecter</Link><Link className="bouton principal" to="/inscription">Ouvrir un compte</Link></>}
        </nav>
      </header>
      <main>
        <section className="intro">
          <h1>Une preuve qu'on ne peut pas retoucher en silence</h1>
          <p>Déposez une photo, un message ou un document. Scellé garde son empreinte : la moindre modification se voit.</p>
          {!connecte && <div className="actions gauche"><BoutonEssai principal /><Link to="/simulation">Simuler une fraude</Link></div>}
        </section>

        <section className={`essai ${intact ? "" : "modifie"}`} aria-label="Essai interactif">
          <div className="scene">
            <canvas ref={toile} width={L} height={H} onClick={cliquer} aria-label="Photo d'essai : cliquez pour modifier un pixel" />
            {changes > 0 && <i style={{ left: `${(point[0] / L) * 100}%`, top: `${(point[1] / H) * 100}%` }} aria-hidden="true" />}
          </div>
          <div className="lecture">
            <p className="verdict" aria-live="polite">{intact ? "Intact" : "Modifié"}</p>
            <p>{intact ? "Cliquez sur la photo pour changer un seul pixel, d'une seule nuance." : `Vos yeux ne voient rien. Pourtant, ${differents} caractères sur 64 ont changé.`}</p>
            {actuelle && <><Empreinte valeur={actuelle} reference={original} grande /><Hachage valeur={actuelle} /></>}
            <div className="actions gauche">
              {intact ? <button onClick={() => modifier(6, 5)}>Changer un pixel</button>
                : <button onClick={() => { pixels.current = scene(); setChanges(0); void dessiner(); }}>Remettre l'original</button>}
            </div>
          </div>
        </section>

        <section className="chaine">
          <h2>De la capture au tribunal, sans rupture</h2>
          <ol>
            <li><h3>Vous capturez</h3><p>Photo, vidéo ou fichier, même sans réseau. L'envoi se fait dès que la connexion revient.</p></li>
            <li><h3>Scellé inscrit</h3><p>L'empreinte entre dans un registre signé, où chaque ligne dépend de la précédente. Un tiers peut en certifier la date.</p></li>
            <li><h3>Vous choisissez qui voit</h3><p>Association, avocat, commissaire de justice. Vous ouvrez et fermez chaque accès.</p></li>
            <li><h3>N'importe qui vérifie</h3><p>Un juge scanne le code et dépose le fichier : intact ou modifié. Sans compte.</p></li>
          </ol>
        </section>

        <section className="limites">
          <h2>Ce que le scellé ne prouve pas</h2>
          <p>Il garantit que le fichier n'a pas changé depuis son dépôt. Il ne garantit ni l'heure de la prise de vue, ni la réalité de la scène. Le juge reste libre d'apprécier la preuve.</p>
        </section>
        <Urgences />
      </main>
      <Pied />
    </div>
  );
}

export function Urgences() {
  return (
    <aside className="urgences" aria-label="Numéros d'aide en France">
      <h2>Vous êtes en danger ?</h2>
      <ul>
        <li><a href="tel:17">17</a> Police et gendarmerie</li>
        <li><a href="sms:114">114</a> Par SMS, si vous ne pouvez pas parler</li>
        <li><a href="tel:3919">3919</a> Violences faites aux femmes, écoute</li>
        <li><a href="tel:116006">116 006</a> Aide aux victimes, 7 jours sur 7</li>
      </ul>
    </aside>
  );
}
