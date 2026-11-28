// Une session déjà ouverte ne doit pas laisser la clé du lien dans la barre d’adresse.
if (window.location.hash.startsWith('#cle=')) {
    window.history.replaceState(window.history.state, '', window.location.pathname);
}

const accueil = document.querySelector('#accueil');
const galerie = document.querySelector('#galerie');
const entrer = document.querySelector('#entrer');
const titreGalerie = document.querySelector('#titre-galerie');
const retourAccueil = document.querySelector('#retour-accueil');
const grille = document.querySelector('#grille');
const etat = document.querySelector('#etat');
const actualiser = document.querySelector('#actualiser');
const dossiers = document.querySelector('#dossiers');
const tri = document.querySelector('#tri');
const filtres = [...document.querySelectorAll('[data-type]')];
const suite = document.querySelector('#suite');
const visionneuse = document.querySelector('#visionneuse');
const badgeVideoLongue = document.querySelector('#badge-video-longue');
const vedetteActive = document.querySelector('#vedette-active');
vedetteActive.append(badgeVideoLongue.content.cloneNode(true));
const mediaActif = document.querySelector('#media-actif');
const precedent = document.querySelector('#precedent');
const suivant = document.querySelector('#suivant');
const fermer = document.querySelector('#fermer');
const copierChemin = document.querySelector('#copier-chemin');
const etatCopie = document.querySelector('#etat-copie');
const copieManuelle = document.querySelector('#copie-manuelle');
const cheminMedia = document.querySelector('#chemin-media');
const garder = document.querySelector('#garder');
const supprimer = document.querySelector('#supprimer');
const erreurTri = document.querySelector('#erreur-tri');
const confirmation = document.querySelector('#confirmation');
const annuler = document.querySelector('#annuler-suppression');
const confirmer = document.querySelector('#confirmer-suppression');
const formatDate = new Intl.DateTimeFormat('fr', { dateStyle: 'medium' });
const taillePage = 60;

let medias = [];
let selection = [];
let type = '';
let affiches = 0;
let indexActif = -1;
let depart = null;
let enCours = false;
let versionConfirmee = null;
let revisionCopie = 0;

function ajouterMedias() {
    const fragment = document.createDocumentFragment();
    const fin = Math.min(affiches + taillePage, selection.length);
    for (let index = affiches; index < fin; index++) {
        const media = selection[index];
        const item = document.createElement('li');
        const bouton = document.createElement('button');
        bouton.type = 'button';
        bouton.className = 'carte';
        bouton.addEventListener('click', () => ouvrir(index));

        const vignette = document.createElement('img');
        vignette.src = `/vignette/${media.id}`;
        vignette.alt = '';
        vignette.loading = 'lazy';
        vignette.decoding = 'async';

        const nom = document.createElement('span');
        nom.className = 'nom';
        nom.textContent = media.nom;
        const meta = document.createElement('span');
        meta.className = 'meta';
        const date = formatDate.format(new Date(media.date));
        meta.textContent = media.type === 'video' ? `Vidéo · ${date}` : date;
        bouton.append(vignette, nom, meta);
        if (media.vedette) {
            item.classList.add('vedette');
            bouton.append(badgeVideoLongue.content.cloneNode(true));
        }
        if (media.garde) {
            const pastille = document.createElement('span');
            pastille.className = 'pastille';
            pastille.textContent = 'Gardé';
            bouton.append(pastille);
        }
        if (media.copies > 1) {
            const pastille = document.createElement('span');
            pastille.className = 'pastille pastille-copies';
            pastille.textContent = `×${media.copies}`;
            pastille.setAttribute('aria-label', `${media.copies} exemplaires identiques`);
            bouton.append(pastille);
        }
        item.append(bouton);
        fragment.append(item);
    }
    grille.append(fragment);
    affiches = fin;
    suite.hidden = affiches >= selection.length;
}

function filtrer(nombre = taillePage) {
    selection = medias.filter(media => (!type || media.type === type)
        && (!dossiers.value || (media.dossiers ?? [media.dossier]).includes(dossiers.value))
        && (!tri.value || media.garde === (tri.value === 'gardes')));
    affiches = 0;
    grille.replaceChildren();
    while (affiches < Math.min(nombre, selection.length)) ajouterMedias();
    suite.hidden = affiches >= selection.length;
    const total = selection.length;
    etat.textContent = total ? `${total} média${total > 1 ? 's' : ''}` : 'Aucun média à afficher.';
}

async function charger() {
    if (actualiser.disabled) return;
    actualiser.disabled = true;
    grille.inert = true;
    etat.textContent = 'Chargement…';
    try {
        const reponse = await fetch('/api/medias');
        if (reponse.status === 401) {
            location.assign('/');
            return;
        }
        if (!reponse.ok) throw new Error();
        medias = await reponse.json();
        const dossierActif = dossiers.value;
        const noms = [...new Set(medias.flatMap(media => media.dossiers ?? [media.dossier]))];
        noms.sort((a, b) => a.localeCompare(b, 'fr'));
        dossiers.replaceChildren(new Option('Tous les dossiers', ''));
        for (const nom of noms) {
            const option = document.createElement('option');
            option.value = nom;
            option.textContent = nom;
            dossiers.append(option);
        }
        dossiers.value = noms.includes(dossierActif) ? dossierActif : '';
        filtrer();
    } catch {
        etat.textContent = 'Impossible de charger les médias. Réessayez avec Actualiser.';
    } finally {
        grille.inert = false;
        actualiser.disabled = false;
    }
}

function retirerMedia() {
    const video = mediaActif.querySelector('video');
    if (video) {
        video.pause();
        video.removeAttribute('src');
        video.load();
    }
    mediaActif.replaceChildren();
}

function afficherMedia(media) {
    const element = document.createElement(media.type === 'video' ? 'video' : 'img');
    if (media.type === 'video') {
        element.controls = true;
        element.playsInline = true;
        element.preload = 'metadata';
    } else {
        element.alt = '';
    }
    element.addEventListener('error', () => {
        if (!element.isConnected) return;
        const message = document.createElement('p');
        message.textContent = 'Ce média ne peut pas être lu.';
        element.replaceWith(message);
    });
    element.src = `/media/${media.id}`;
    mediaActif.append(element);
}

function ouvrir(index) {
    if (enCours || confirmation.open) return;
    const media = selection[index];
    if (!media) return;

    indexActif = index;
    effacerCopie();
    retirerMedia();
    afficherMedia(media);
    vedetteActive.hidden = !media.vedette;
    document.querySelector('#nom-media').textContent = media.nom;
    document.querySelector('#position').textContent = `${index + 1} / ${selection.length}`;
    garder.textContent = media.garde ? 'Ne plus garder' : 'Garder';
    messageTri('');
    actualiserCommandes();
    if (!visionneuse.open) visionneuse.showModal();
}

function effacerCopie() {
    revisionCopie++;
    etatCopie.textContent = '';
    copieManuelle.hidden = true;
    cheminMedia.value = '';
}

async function copierCheminActif() {
    const chemin = selection[indexActif]?.chemin;
    if (!chemin) return;
    effacerCopie();
    const revision = revisionCopie;
    try {
        await navigator.clipboard.writeText(chemin);
    } catch {
        if (!visionneuse.open || revision !== revisionCopie) return;
        cheminMedia.value = chemin;
        copieManuelle.hidden = false;
        cheminMedia.focus();
        cheminMedia.select();
        return;
    }
    if (visionneuse.open && revision === revisionCopie) {
        etatCopie.textContent = `Chemin copié : ${chemin}`;
    }
}

function messageTri(message) {
    erreurTri.hidden = !message;
    erreurTri.textContent = message;
}

function actualiserCommandes() {
    precedent.disabled = enCours || indexActif <= 0;
    suivant.disabled = enCours || indexActif >= selection.length - 1;
    copierChemin.disabled = enCours || !selection[indexActif]?.chemin;
    garder.disabled = enCours;
    supprimer.disabled = enCours || Boolean(selection[indexActif]?.garde);
    fermer.disabled = enCours;
    annuler.disabled = enCours;
    confirmer.disabled = enCours;
}

async function modifierMedia(route, champ, valeur) {
    const media = selection[indexActif];
    if (enCours || !media) return;
    const suppression = champ === 'confirmation';
    if (suppression && (!confirmation.open || media.garde)) return;
    const donnees = { id: media.id, [champ]: valeur };
    if (suppression) donnees.version = versionConfirmee;
    if (suppression) confirmation.close();
    messageTri('');
    enCours = true;
    actualiserCommandes();
    const videoRetiree = suppression && media.type === 'video';
    if (videoRetiree) retirerMedia();
    try {
        const reponse = await fetch(route, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-Galerie': '1' },
            body: JSON.stringify(donnees),
        });
        if (reponse.status === 401) {
            throw new Error('Session expirée. Rechargez la galerie pour vous reconnecter.');
        }
        if (!reponse.ok) {
            const contenu = await reponse.json().catch(() => null);
            throw new Error(contenu?.erreur || 'Action impossible. Réessayez.');
        }
    } catch (erreur) {
        if (videoRetiree) afficherMedia(media);
        messageTri(erreur instanceof TypeError ? 'Connexion interrompue. Actualisez la galerie.' : erreur.message);
        return;
    } finally {
        enCours = false;
        actualiserCommandes();
    }
    const apres = selection.slice(indexActif + 1);
    const avant = selection.slice(0, indexActif).reverse();
    if (suppression) {
        medias = medias.filter(item => item !== media);
    } else {
        media.garde = valeur;
    }
    filtrer(Math.max(affiches, taillePage));
    const disponibles = new Set(selection);
    const ordre = suppression || valeur ? [...apres, media, ...avant] : [media, ...apres, ...avant];
    const cible = ordre.find(item => disponibles.has(item));
    if (cible) {
        ouvrir(selection.indexOf(cible));
        garder.focus();
    } else {
        visionneuse.close();
    }
}

for (const filtre of filtres) {
    filtre.addEventListener('click', () => {
        type = filtre.dataset.type;
        for (const bouton of filtres) bouton.setAttribute('aria-pressed', String(bouton === filtre));
        filtrer();
    });
}
dossiers.addEventListener('change', () => filtrer());
tri.addEventListener('change', () => filtrer());
actualiser.addEventListener('click', charger);
suite.addEventListener('click', ajouterMedias);
precedent.addEventListener('click', () => ouvrir(indexActif - 1));
suivant.addEventListener('click', () => ouvrir(indexActif + 1));
fermer.addEventListener('click', () => visionneuse.close());
copierChemin.addEventListener('click', copierCheminActif);
garder.addEventListener('click', () => modifierMedia('/api/garder', 'garde', !selection[indexActif]?.garde));
supprimer.addEventListener('click', () => {
    const media = selection[indexActif];
    if (enCours || !media || media.garde || confirmation.open) return;
    document.querySelector('#nom-confirmation').textContent = media.nom;
    document.querySelector('#confirmation-unique').hidden = media.copies > 1;
    const confirmationCopies = document.querySelector('#confirmation-copies');
    confirmationCopies.hidden = !(media.copies > 1);
    confirmationCopies.textContent = `Les ${media.copies} exemplaires identiques seront déplacés dans la corbeille du PC.`;
    versionConfirmee = media.version;
    confirmation.showModal();
    annuler.focus();
});
annuler.addEventListener('click', () => confirmation.close());
confirmer.addEventListener('click', () => modifierMedia('/api/supprimer', 'confirmation', true));
visionneuse.addEventListener('close', () => {
    effacerCopie();
    retirerMedia();
    if (document.activeElement === document.body) {
        const carte = grille.children[Math.min(indexActif, affiches - 1)]?.firstElementChild;
        (carte || tri).focus();
    }
});
visionneuse.addEventListener('cancel', evenement => {
    if (enCours) evenement.preventDefault();
});
visionneuse.addEventListener('keydown', evenement => {
    if (evenement.target === cheminMedia || evenement.target.closest('video')) return;
    if (evenement.key === 'ArrowLeft' || evenement.key === 'ArrowRight') {
        evenement.preventDefault();
        ouvrir(indexActif + (evenement.key === 'ArrowLeft' ? -1 : 1));
    }
});
mediaActif.addEventListener('touchstart', evenement => {
    if (evenement.touches.length === 1) {
        const { clientX: x, clientY: y } = evenement.touches[0];
        depart = { x, y };
    } else {
        depart = null;
    }
}, { passive: true });
mediaActif.addEventListener('touchcancel', () => { depart = null; });
mediaActif.addEventListener('touchend', evenement => {
    if (!depart || evenement.touches.length) return;
    const { clientX: x, clientY: y } = evenement.changedTouches[0];
    const delta = x - depart.x;
    if (Math.abs(delta) > 55 && Math.abs(delta) > 1.5 * Math.abs(y - depart.y)) {
        ouvrir(indexActif + (delta > 0 ? -1 : 1));
    }
    depart = null;
}, { passive: true });

entrer.addEventListener('click', () => {
    accueil.hidden = true;
    galerie.hidden = false;
    titreGalerie.focus();
    charger();
});
retourAccueil.addEventListener('click', () => {
    galerie.hidden = true;
    accueil.hidden = false;
    entrer.focus();
});
