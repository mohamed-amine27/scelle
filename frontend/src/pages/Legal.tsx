import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Marque } from "../App";
import { useDonnees, useTitre } from "../outils";
import type { Options } from "../types";

function Page({ titre, children }: { titre: string; children: ReactNode }) {
  useTitre(titre);
  return (
    <>
      <header className="entete"><Link to="/"><Marque /></Link></header>
      <main className="legal"><h1>{titre}</h1>{children}</main>
    </>
  );
}
const Info = ({ valeur }: { valeur?: string }) => (valeur ? <>{valeur}</> : <mark>À compléter par l'exploitant du site</mark>);

export function MentionsLegales() {
  const { donnees } = useDonnees<Options>("/public/options");
  const e = donnees?.editeur;
  return (
    <Page titre="Mentions légales">
      <dl>
        <div><dt>Éditeur</dt><dd><Info valeur={e?.nom} /></dd></div>
        <div><dt>Adresse</dt><dd><Info valeur={e?.adresse} /></dd></div>
        <div><dt>Contact</dt><dd><Info valeur={e?.contact} /></dd></div>
        <div><dt>Directeur de la publication</dt><dd><Info valeur={e?.directeur} /></dd></div>
        <div><dt>Hébergeur (nom, adresse, téléphone)</dt><dd><Info valeur={e?.hebergeur} /></dd></div>
      </dl>
      <section><h2>Ce que ce service n'est pas</h2>
        <p>Scellé ne donne pas de conseil juridique et ne remplace ni une plainte, ni un avocat. Les délais affichés sont indicatifs. Le juge apprécie librement la valeur d'une preuve.</p></section>
      <p><Link to="/confidentialite">Confidentialité</Link></p>
    </Page>
  );
}

export function Confidentialite() {
  const { donnees } = useDonnees<Options>("/public/options");
  return (
    <Page titre="Confidentialité">
      <p>Responsable du traitement : <Info valeur={donnees?.editeur.nom} />. Pour toute demande : <Info valeur={donnees?.editeur.contact} />.</p>
      <section><h2>Ce que nous gardons, et combien de temps</h2>
        <dl>
          <div><dt>Compte</dt><dd>Nom, e-mail et mot de passe haché, jusqu'à la suppression du compte. Une adresse jamais confirmée, sans dossier, est effacée après 7 jours.</dd></div>
          <div><dt>Dossiers</dt><dd>Preuves, faits, messages, échéances et constats, chiffrés, jusqu'à ce que le déclarant les supprime.</dd></div>
          <div><dt>Registre</dt><dd>Empreintes, dates et identifiants techniques, sans nom ni texte. Il n'est jamais effacé : c'est ce qui permet de détecter une fraude.</dd></div>
          <div><dt>Sécurité</dt><dd>Une empreinte de votre adresse IP et les connexions refusées, pendant 1 jour. L'hébergeur tient aussi ses propres journaux.</dd></div>
          <div><dt>E-mails envoyés</dt><dd>Adresse et objet, pendant 30 jours. Le texte est effacé dès l'envoi.</dd></div>
          <div><dt>Notifications lues</dt><dd>180 jours.</dd></div>
          <div><dt>Essai sans compte</dt><dd>Les fichiers que vous y déposez sont effacés après 24 heures, ou dès que vous terminez l'essai. N'y mettez rien de personnel.</dd></div>
          <div><dt>Sauvegardes</dt><dd>Chiffrées. Un contenu supprimé y reste jusqu'à leur remplacement par de plus récentes.</dd></div>
        </dl></section>
      <section><h2>Pourquoi</h2>
        <p>Pour fournir le service que vous demandez (exécution du contrat) et le protéger contre les abus (intérêt légitime). Les e-mails d'information et votre position dépendent de votre accord, que vous pouvez retirer.</p>
        <p><mark>À faire valider par un juriste :</mark> un dossier peut contenir des données de santé ou décrire des infractions, soumises à des règles plus strictes (articles 9 et 10 du RGPD).</p></section>
      <section><h2>Qui y a accès</h2>
        <p>Les personnes que vous invitez, et elles seules. Vous fermez leur accès quand vous voulez ; les fichiers déjà téléchargés restent chez elles. L'administrateur ne voit pas le contenu des dossiers dans l'application.</p>
        <p>Nos prestataires : l'hébergeur{donnees?.fichiers_externes && ", le stockage des fichiers, qui ne reçoit que des blocs chiffrés"}{donnees?.courriels && ", le service d'e-mails"}{donnees?.horodatage && ", et l'autorité d'horodatage, qui ne reçoit qu'une empreinte"}.</p></section>
      <section><h2>Sur votre appareil</h2>
        <p>Aucun traceur publicitaire. Votre navigateur garde votre session, le titre de vos dossiers jusqu'à la déconnexion, et vos captures en attente, chiffrées.</p></section>
      <section><h2>Vos droits</h2>
        <p>Vous pouvez consulter, corriger, exporter et supprimer vos données depuis le site. Pour une autre demande (limitation, opposition), écrivez au contact ci-dessus. Vous pouvez aussi saisir l'autorité de protection des données de votre pays : la CNIL en France (<a href="https://www.cnil.fr">cnil.fr</a>), l'INPDP en Tunisie (<a href="https://www.inpdp.tn">inpdp.tn</a>).</p></section>
      <p><Link to="/mentions-legales">Mentions légales</Link></p>
    </Page>
  );
}

export function Conditions() {
  const { donnees } = useDonnees<Options>("/public/options");
  const e = donnees?.editeur;
  return (
    <Page titre="Conditions d'utilisation">
      <p><mark>Modèle à faire valider par un juriste avant d'ouvrir le site au public.</mark></p>
      <section><h2>Le service</h2>
        <p>Scellé, édité par <Info valeur={e?.nom} />, permet de dater des fichiers, de prouver qu'ils n'ont pas changé, et de les partager avec les personnes choisies : avocat, association ou commissaire de justice.</p></section>
      <section><h2>Les comptes</h2>
        <p>Une personne qui veut garder des preuves ouvre elle-même son compte, avec une adresse e-mail qu'elle confirme. Les comptes des professionnels et des administrateurs sont ouverts sur invitation, après vérification de leur qualité. Chacun garde son mot de passe secret et prévient le contact ci-dessous en cas de perte ou de vol.</p></section>
      <section><h2>Ce que vous vous engagez à faire</h2>
        <ul>
          <li>Ne déposer que des fichiers que vous avez le droit de détenir et de partager.</li>
          <li>Ne pas déposer de contenu illicite, ni utiliser le service pour surveiller ou harceler quelqu'un.</li>
          <li>Ne pas chercher à contourner la sécurité du service ni à accéder aux dossiers des autres.</li>
        </ul></section>
      <section><h2>Ce que garantit le service</h2>
        <p>Le service garantit qu'un fichier scellé n'a pas changé depuis la date affichée, en comparant son empreinte au registre signé. Il ne garantit pas que le contenu du fichier est vrai, ni la décision d'un juge : celui-ci apprécie librement la valeur d'une preuve. Le service ne donne pas de conseil juridique, et les délais affichés sont indicatifs.</p></section>
      <section><h2>Disponibilité</h2>
        <p>Le service est accessible en continu, sauf maintenance ou panne. Des sauvegardes chiffrées sont faites régulièrement. Gardez aussi une copie de vos fichiers importants, et exportez votre dossier avant une audience.</p></section>
      <section><h2>Suspension et fermeture</h2>
        <p>Un compte qui ne respecte pas ces conditions peut être suspendu. Vous pouvez supprimer votre compte à tout moment depuis « Mon compte ». Un déclarant peut exporter son dossier avant.</p></section>
      <section><h2>Évolution des conditions</h2>
        <p>Toute modification importante est annoncée par e-mail au moins 15 jours avant d'entrer en vigueur.</p></section>
      <section><h2>Contact et droit applicable</h2>
        <p>Contact : <Info valeur={e?.contact} />. Droit applicable et tribunal compétent : <mark>à préciser par l'exploitant du site</mark>.</p></section>
      <p><Link to="/mentions-legales">Mentions légales</Link> · <Link to="/confidentialite">Confidentialité</Link></p>
    </Page>
  );
}

export const Pied = () => (
  <footer className="pied"><Link to="/mentions-legales">Mentions légales</Link><Link to="/conditions">Conditions d'utilisation</Link><Link to="/confidentialite">Confidentialité</Link></footer>
);
