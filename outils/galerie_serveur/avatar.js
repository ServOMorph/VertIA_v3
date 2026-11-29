const id = nom => document.getElementById(nom);
const onglets = [...document.querySelectorAll('[data-vue]')];
const ordre = ['face', 'profil_gauche', 'dos', 'profil_droit'];
let choix = '';
let vueChoisie = false;
let signature = '';
let chargement = false;
let serie = [];
let position = 0;
let depart = null;
let avatarAffiche = null;
let lancement = false;
let creationAttendue = null;

function element(tag, contenu, classe) {
    const noeud = document.createElement(tag);
    if (contenu != null) noeud.textContent = contenu;
    if (classe) noeud.className = classe;
    return noeud;
}

function url(fichier) {
    return `/avatar-fichier/${fichier.id}?v=${encodeURIComponent(fichier.version)}`;
}

function afficherVue(nom) {
    for (const onglet of onglets) {
        const actif = onglet.dataset.vue === nom;
        onglet.setAttribute('aria-pressed', actif);
        id(onglet.dataset.vue).hidden = !actif;
    }
}

function montrer(delta) {
    const nombre = serie.length;
    position = (position + delta + nombre) % nombre;
    const { fichier, legende } = serie[position];
    id('photo').src = url(fichier);
    id('photo').alt = legende;
    id('legende').textContent = legende;
    id('position').textContent = `${position + 1} / ${nombre}`;
    id('precedent').disabled = id('suivant').disabled = nombre < 2;
}

function ouvrir(cliches, index) {
    serie = cliches;
    position = index;
    montrer(0);
    id('visionneuse').showModal();
}

function cliche(cliches, index, titre, badges, retenue) {
    const action = element('button', null, retenue ? 'cliche retenue' : 'cliche');
    action.type = 'button';
    action.setAttribute('aria-label', `Voir en grand : ${titre}`);
    const image = element('img');
    image.src = url(cliches[index].fichier);
    image.alt = '';
    image.loading = 'lazy';
    image.decoding = 'async';
    action.append(image, element('strong', titre), ...badges);
    action.addEventListener('click', () => ouvrir(cliches, index));
    return action;
}

function ligne(...contenu) {
    const item = element('li');
    item.append(...contenu);
    return item;
}

function afficherProgression(avatar) {
    const { repondues, total } = avatar.progression;
    id('progression').max = total || 1;
    id('progression').value = repondues;
    id('compte').textContent = `${repondues} / ${total} réponses`;
    const photos = Object.values(avatar.vues).filter(vue => vue.etat === 'prete').length;
    id('palier').textContent = photos === 4 ? 'Les quatre photos sont prêtes'
        : photos ? 'La séance photo avance'
        : avatar.esquisses.some(e => e.choisie) ? 'Un visage est choisi'
        : avatar.esquisses.length ? 'Les premiers visages sont là'
        : total && repondues === total ? 'Portrait-robot complet'
        : 'Le portrait se dessine';
    id('en-cours').hidden = !avatar.en_cours;
    id('en-cours').textContent = 'Une image est en préparation. La page se met à jour toute seule.';
}

function afficherPortrait(avatar) {
    const themes = new Map();
    for (const reponse of avatar.portrait) {
        if (!themes.has(reponse.theme)) themes.set(reponse.theme, []);
        themes.get(reponse.theme).push(reponse);
    }
    const cartes = [...themes].map(([theme, reponses]) => {
        const carte = element('section', null, 'theme');
        const liste = element('dl');
        for (const reponse of reponses) {
            const groupe = element('div');
            groupe.append(element('dt', reponse.question), element('dd', reponse.reponse));
            liste.append(groupe);
        }
        carte.append(element('h2', theme), liste);
        return carte;
    });
    id('reponses').replaceChildren(...(cartes.length ? cartes
        : [element('p', 'Les réponses apparaîtront ici.', 'theme')]));
}

function afficherEsquisses(avatar) {
    const cliches = avatar.esquisses.map(e => ({ fichier: e.fichier, legende: `Esquisse ${e.id}` }));
    id('aide-esquisses').textContent = !cliches.length ? 'Les portraits d’essai apparaîtront ici.'
        : avatar.esquisses.some(e => e.choisie) ? 'Le visage retenu sert de modèle au studio.'
        : 'Indiquez le numéro de votre portrait préféré dans la conversation.';
    id('galerie-esquisses').replaceChildren(...avatar.esquisses.map((esquisse, index) => {
        const badges = [];
        if (esquisse.choisie) badges.push(element('span', 'Choisie', 'badge choisie'));
        if (!esquisse.a_jour) badges.push(element('span', 'Réglages précédents', 'badge'));
        return ligne(cliche(cliches, index, `Esquisse ${esquisse.id}`, badges, esquisse.choisie));
    }));
}

function afficherStudio(avatar) {
    const presentes = ordre.filter(cle => avatar.vues[cle]?.fichier);
    const cliches = presentes.map(cle => ({ fichier: avatar.vues[cle].fichier, legende: avatar.vues[cle].nom }));
    id('photos').replaceChildren(...ordre.filter(cle => avatar.vues[cle]).map(cle => {
        const vue = avatar.vues[cle];
        const badges = [];
        if (vue.en_cours) badges.push(element('span', 'En préparation', 'badge'));
        if (vue.etat === 'a_refaire') badges.push(element('span', 'À refaire', 'badge'));
        if (vue.etat === 'prete') badges.push(element('span', vue.retouchee ? 'Retouchée' : 'Prête', 'badge choisie'));
        if (vue.fichier) return ligne(cliche(cliches, presentes.indexOf(cle), vue.nom, badges, false));
        const vide = element('div', null, 'cliche');
        vide.append(element('div', 'Photo à venir', 'attente'), element('strong', vue.nom), ...badges);
        return ligne(vide);
    }));
    id('planche').hidden = !avatar.planche;
    id('planche').onclick = avatar.planche
        ? () => ouvrir([{ fichier: avatar.planche, legende: 'Planche des quatre vues' }], 0) : null;
}

function titreCreation(creation) {
    return `Création ${creation.numero}`;
}

function etatCreation(creation) {
    if (creation.statut === 'en_cours') return 'En cours';
    return creation.statut === 'livree' ? 'Livrée' : 'Échec';
}

function actualiserFormulaire() {
    const avatar = avatarAffiche?.nom === choix ? avatarAffiche : null;
    const face = avatar?.vues.face?.fichier;
    const creations = avatar?.creations;
    const attente = creationAttendue?.nom === choix;
    const derniere = creations?.[0];
    const enCours = attente || creations?.some(creation => creation.statut === 'en_cours');
    id('generer').disabled = !creations || !face || lancement || enCours;
    id('consigne').readOnly = lancement;
    const etat = lancement ? 'Envoi de la demande…'
        : attente ? 'En cours. La galerie actualise automatiquement le suivi.'
        : derniere ? `${titreCreation(derniere)} · ${etatCreation(derniere)}`
        : avatar && !creations ? 'Les créations sont momentanément indisponibles.'
        : avatar && !face ? 'Une vue de face est nécessaire pour créer une image.' : '';
    if (id('etat-creation').textContent !== etat) id('etat-creation').textContent = etat;
}

function afficherCreations(avatar) {
    const creations = avatar.creations ?? [];
    if (creationAttendue?.nom === avatar.nom
            && creations.some(creation => creation.numero === creationAttendue.numero)) {
        creationAttendue = null;
    }
    actualiserFormulaire();
    const livrees = creations.filter(creation => creation.fichier);
    const cliches = livrees.map(creation => ({ fichier: creation.fichier, legende: titreCreation(creation) }));
    let index = 0;
    id('galerie-creations').replaceChildren(...creations.map(creation => {
        const titre = titreCreation(creation);
        const badge = element('span', etatCreation(creation), creation.fichier ? 'badge choisie' : 'badge');
        if (creation.fichier) return ligne(cliche(cliches, index++, titre, [badge], false));
        const carte = element('div', null, 'cliche');
        carte.append(element('strong', titre), badge,
            element('p', creation.message || 'La galerie actualise automatiquement le suivi.'));
        return ligne(carte);
    }));
}

function afficher(avatar) {
    avatarAffiche = avatar;
    afficherProgression(avatar);
    afficherPortrait(avatar);
    afficherEsquisses(avatar);
    afficherStudio(avatar);
    afficherCreations(avatar);
    if (!vueChoisie) {
        vueChoisie = true;
        const photos = Object.values(avatar.vues).some(vue => vue.fichier);
        afficherVue(photos ? 'studio' : avatar.esquisses.length ? 'esquisses' : 'portrait');
    }
}

function message(contenu) {
    id('etat').textContent = contenu;
    id('etat').hidden = !contenu;
}

function erreurCreation(contenu) {
    id('erreur-creation').textContent = contenu;
    id('erreur-creation').hidden = !contenu;
}

async function generer(evenement) {
    evenement.preventDefault();
    if (id('generer').disabled) return;
    const nom = choix;
    const consigne = id('consigne').value;
    lancement = true;
    erreurCreation('');
    actualiserFormulaire();
    try {
        const reponse = await fetch(`/api/avatars/${encodeURIComponent(nom)}/creations`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-Galerie': '1' },
            body: JSON.stringify({ consigne }),
            signal: AbortSignal.timeout(15000),
        });
        const resultat = await reponse.json();
        if (!reponse.ok) {
            if (nom === choix) erreurCreation(resultat.erreur);
            return;
        }
        creationAttendue = { nom, numero: resultat.numero };
        signature = '';
        if (nom === choix) id('consigne').value = '';
    } catch {
        if (nom === choix) {
            erreurCreation('La galerie n’a pas pu confirmer l’envoi. Vérifiez l’état avant de réessayer.');
        }
    } finally {
        lancement = false;
        actualiserFormulaire();
        actualiser();
    }
}

async function lire(chemin) {
    const reponse = await fetch(chemin, { cache: 'no-store', signal: AbortSignal.timeout(9000) });
    if (reponse.status === 401) throw new Error('Session expirée. Revenez à la galerie pour vous reconnecter.');
    if (!reponse.ok) throw new Error('L’avatar est momentanément indisponible.');
    return reponse.json();
}

async function actualiser() {
    if (chargement || document.hidden) return;
    chargement = true;
    let demande;
    try {
        const avatars = await lire('/api/avatars');
        if (!avatars.some(a => a.nom === choix)) choix = avatars[0]?.nom ?? '';
        const noms = avatars.map(a => a.nom);
        if ([...id('projet').options].map(o => o.value).join() !== noms.join()) {
            id('projet').replaceChildren(...noms.map(nom => element('option', nom)));
        }
        id('projet').value = choix;
        id('projet').parentElement.hidden = avatars.length < 2;
        if (!choix) {
            id('atelier').hidden = true;
            signature = '';
            message('Aucun avatar pour le moment. Il apparaîtra dès la première question.');
            return;
        }
        demande = choix;
        const avatar = await lire(`/api/avatars/${encodeURIComponent(demande)}`);
        if (demande !== choix) return;
        if (!avatar.etat_disponible) {
            id('atelier').hidden = true;
            signature = '';
            message('Le carnet de cet avatar est illisible pour le moment.');
            return;
        }
        // La date change sans que le contenu change : elle ne doit pas reconstruire la page.
        const contenu = JSON.stringify({ ...avatar, date: null });
        if (contenu !== signature) {
            signature = contenu;
            afficher(avatar);
        }
        id('atelier').hidden = false;
        message('');
    } catch (erreur) {
        message(erreur instanceof Error ? erreur.message : 'Actualisation indisponible.');
    } finally {
        chargement = false;
        if (demande && demande !== choix) actualiser();
    }
}

for (const onglet of onglets) onglet.addEventListener('click', () => afficherVue(onglet.dataset.vue));
id('form-creation').addEventListener('submit', generer);
id('projet').addEventListener('change', evenement => {
    choix = evenement.target.value;
    vueChoisie = false;
    signature = '';
    id('consigne').value = '';
    erreurCreation('');
    actualiserFormulaire();
    actualiser();
});
id('fermer').addEventListener('click', () => id('visionneuse').close());
id('precedent').addEventListener('click', () => montrer(-1));
id('suivant').addEventListener('click', () => montrer(1));
id('visionneuse').addEventListener('keydown', evenement => {
    if (evenement.key === 'ArrowLeft') montrer(-1);
    if (evenement.key === 'ArrowRight') montrer(1);
});
id('photo').addEventListener('touchstart', evenement => {
    depart = evenement.touches.length === 1 ? evenement.touches[0].clientX : null;
}, { passive: true });
id('photo').addEventListener('touchend', evenement => {
    if (depart === null || evenement.touches.length) return;
    const ecart = evenement.changedTouches[0].clientX - depart;
    if (Math.abs(ecart) > 45) montrer(ecart < 0 ? 1 : -1);
}, { passive: true });
document.addEventListener('visibilitychange', () => { if (!document.hidden) actualiser(); });
setInterval(actualiser, 10000);
actualiser();
