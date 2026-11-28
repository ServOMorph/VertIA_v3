const id = nom => document.getElementById(nom);
const liste = valeur => Array.isArray(valeur) ? valeur : [];
const texte = valeur => typeof valeur === 'string' ? valeur : '';
const date = new Intl.DateTimeFormat('fr', { dateStyle: 'short', timeStyle: 'short' });
const formatNombre = new Intl.NumberFormat('fr', { maximumFractionDigits: 1 });
const mouvementReduit = matchMedia('(prefers-reduced-motion: reduce)');
const etapes = {
    brief: 'Brief', script: 'Script', style: 'Style', musique: 'Musique', analyse: 'Analyse', plans: 'Plans',
    prompts: 'Prompts', images: 'Images', videos: 'Vidéos', montage: 'Montage', effets: 'Effets',
    titrage: 'Titrage et crédits', export: 'Export',
};
const etiquettes = {
    fait: ['★', 'Terminé'], actif: ['▶', 'En cours'], pret: ['◇', 'À faire'],
    attente: ['■', 'Verrouillé'], perime: ['↻', 'À refaire'],
};
const onglets = [...document.querySelectorAll('[data-vue]')];
const coffres = new Map();
const cartesFrise = new Map();
let vue = 'aventure';
let projet;
let choixProjet = '';
let projetsAffiches = '';
let chargement = false;
let imagePlans = [];
let imagesOuvertes = [];
let imageActive = 0;
let departTactile;
let demandeA = performance.now();
let audioSurprise;
let animationConfettis;
let lecture;
let signatureCinema;
let cinemaEnAttente = false;

function element(tag, contenu, classe) {
    const noeud = document.createElement(tag);
    if (contenu != null) noeud.textContent = contenu;
    if (classe) noeud.className = classe;
    return noeud;
}

function bouton(contenu, action, classe) {
    const noeud = element('button', contenu, classe);
    noeud.type = 'button';
    noeud.addEventListener('click', action);
    return noeud;
}

function url(fichier) {
    return `/clip-fichier/${fichier.id}?v=${encodeURIComponent(fichier.version)}`;
}

function image(fichier) {
    const noeud = element('img');
    noeud.src = url(fichier);
    noeud.alt = fichier.nom;
    noeud.loading = 'lazy';
    noeud.decoding = 'async';
    return noeud;
}

function trouver(relatif) {
    return Object.values(projet.fichiers).flat().find(fichier => fichier.relatif === relatif);
}

function heure(secondes) {
    const secondesEntieres = Math.max(0, Math.floor(secondes));
    const heures = Math.floor(secondesEntieres / 3600);
    const minutes = Math.floor(secondesEntieres / 60) % 60;
    const reste = secondesEntieres % 60;
    if (heures) return `${heures} h ${minutes} min ${reste} s`;
    if (minutes) return `${minutes} min ${reste} s`;
    return `${reste} s`;
}

function taille(octets) {
    if (octets >= 1024 ** 2) return `${formatNombre.format(octets / 1024 ** 2)} Mio`;
    if (octets >= 1024) return `${formatNombre.format(octets / 1024)} Kio`;
    return `${octets} o`;
}

function paires(cible, valeurs, groupes = false) {
    cible.replaceChildren();
    for (const [nom, valeur] of valeurs) {
        if (valeur == null || valeur === '') continue;
        const champs = [element('dt', nom), element('dd', valeur)];
        if (groupes) {
            const groupe = element('div');
            groupe.append(...champs);
            cible.append(groupe);
        } else {
            cible.append(...champs);
        }
    }
}

function plansAvecImages() {
    const fichiers = new Map([...projet.fichiers.images, ...projet.fichiers.videos].map(f => [f.relatif, f]));
    const numeros = new Set();
    return liste(projet.plans.plans)
        .filter(p => Number.isInteger(p?.n) && Number.isFinite(p.debut) && Number.isFinite(p.fin)
            && p.n > 0 && p.debut >= 0 && p.fin > p.debut && p.fin <= 86400)
        .filter(p => !numeros.has(p.n) && numeros.add(p.n))
        .map(plan => {
            const nom = `plan_${String(plan.n).padStart(2, '0')}`;
            return { ...plan, image: fichiers.get(`08_images/${nom}.png`), video: fichiers.get(`09_videos/${nom}.mp4`) };
        }).sort((a, b) => a.debut - b.debut);
}

function etapeDemande(cle) {
    let etape = cle.split('.')[0];
    if (etape === 'styles' || etape.startsWith('style_')) etape = 'style';
    return Object.hasOwn(etapes, etape) ? etape : 'musique';
}

function recompenses(prises) {
    return [
        ['script', 'Premier script', Boolean(trouver('02_script/script.md'))],
        ['style', 'Style choisi', Boolean(projet.choix.style)],
        ['musique', 'Première musique', prises.length > 0 || Boolean(trouver('04_musique/musique.wav'))],
        ['analyse', 'Rythme trouvé', Boolean(projet.analyse.methode)],
        ['plans', 'Découpage', imagePlans.length > 0],
        ['images', 'Toutes les images', imagePlans.length > 0 && imagePlans.every(plan => plan.image)],
        ['video', 'Première vidéo', projet.fichiers.videos.some(f => f.type === 'video')],
        ['videos', 'Toutes les vidéos', imagePlans.length > 0 && imagePlans.every(plan => plan.video)],
        ['export', 'Clip final', Boolean(projet.final)],
    ];
}

function memoriser(cle, valeur) {
    try { localStorage.setItem(cle, JSON.stringify(valeur)); } catch { /* stockage indisponible */ }
}

function souvenir(cle, defaut) {
    try { return JSON.parse(localStorage.getItem(cle)) ?? defaut; } catch { return defaut; }
}

function bilan(nouveautes) {
    const cle = `studio:projet:${projet.nom}`;
    const precedent = souvenir(cle, null);
    if (Array.isArray(precedent) && nouveautes.some(item => !precedent.includes(item))) {
        confettis();
        jouerSon();
    }
    memoriser(cle, nouveautes);
}

function afficherAventure() {
    const terminees = Object.keys(etapes).filter(cle => projet.etapes[cle].etat === 'fait');
    const pourcentage = Math.round(terminees.length * 100 / Object.keys(etapes).length);
    const actives = new Set(projet.demandes.map(demande => etapeDemande(demande.cle)));
    const pretes = cle => projet.etapes[cle].dependances.every(parent => terminees.includes(parent));
    if (!actives.size) {
        const prochaine = Object.keys(etapes).find(cle => projet.etapes[cle].etat === 'a_faire' && pretes(cle));
        if (prochaine) actives.add(prochaine);
    }
    const rang = pourcentage === 100 ? 'Maître du générique' : pourcentage >= 65 ? 'Cinéaste des étoiles'
        : pourcentage >= 30 ? 'Tisseur de scènes' : 'Graine d’aventure';
    id('titre-projet').textContent = projet.titre;
    id('rang').textContent = rang;
    id('score').textContent = `${pourcentage} %`;
    id('experience').value = pourcentage;
    const perime = Object.values(projet.etapes).some(etape => etape.etat === 'perime');
    id('mascotte').dataset.humeur = projet.final ? 'joie' : perime ? 'moue' : projet.demandes.length ? 'surprise' : 'joie';
    id('parole').textContent = projet.final ? 'Le grand écran t’attend !'
        : perime ? 'Une branche a repoussé. On refait le chemin ?'
        : projet.demandes.length ? 'Ça pétille en coulisses !'
        : projet.etat_disponible ? 'Un plan après l’autre, notre histoire grandit.' : 'Je veille sur les trésors en attendant le carnet du projet.';

    const prises = projet.fichiers.musique.filter(f => f.type === 'audio' && f.relatif.startsWith('04_musique/prises/'));
    const duree = Object.values(projet.durees).flat().reduce((total, valeur) => total + valeur, 0);
    paires(id('stats'), [['Images', projet.fichiers.images.filter(f => f.type === 'image').length],
        ['Vidéos', projet.fichiers.videos.filter(f => f.type === 'video').length], ['Prises', prises.length],
        ['Temps de génération', heure(duree)]], true);
    paires(id('reglages'), [['Thème', projet.reglages.theme], ['Durée', projet.reglages.duree_s != null ? `${projet.reglages.duree_s} s` : null],
        ['Format', projet.reglages.format], ['Mode', { auto: 'Automatique', accompagne: 'Accompagné' }[projet.reglages.mode]],
        ['Graine', projet.reglages.graine], ['Style', texte(projet.style.nom) || projet.choix.style], ['Prise retenue', projet.choix.musique]]);

    const niveaux = Object.entries(etapes).map(([cle, nom], index) => {
        const statut = projet.etapes[cle].etat;
        const etat = statut !== 'a_faire' ? statut : actives.has(cle) ? 'actif' : pretes(cle) ? 'pret' : 'attente';
        const [symbole, libelle] = etiquettes[etat];
        const item = element('li');
        const action = bouton(null, () => ouvrirCoffre(cle), 'niveau');
        action.dataset.etat = etat;
        const icone = element('i', symbole);
        icone.setAttribute('aria-hidden', 'true');
        action.append(icone, element('span', `${index + 1}. ${nom}`), element('small', libelle));
        item.append(action);
        return item;
    });
    actualiserEnfants(id('niveaux'), niveaux);
    const succes = recompenses(prises);
    actualiserEnfants(id('succes'), succes.map(([, nom, acquis]) =>
        element('li', acquis ? `★ ${nom} · Débloqué` : `${nom} · À débloquer`, acquis ? 'debloque' : '')));
    bilan([...terminees.map(cle => `niveau:${cle}`), ...succes.filter(([, , acquis]) => acquis).map(([cle]) => `succes:${cle}`)]);
}

function actualiserEnfants(cible, noeuds) {
    if (cible.children.length !== noeuds.length || noeuds.some((noeud, i) => !noeud.isEqualNode(cible.children[i]))) {
        cible.replaceChildren(...noeuds);
    }
}

function afficherCombats() {
    demandeA = performance.now();
    const items = projet.demandes.map(demande => {
        const item = element('li');
        const etape = etapeDemande(demande.cle);
        const indication = demande.identifiant_present ? 'Demande suivie' : 'Identifiant en attente';
        item.append(element('strong', `${etapes[etape]} · ${demande.cle}`), element('small', indication),
            element('small', '', 'chrono'));
        if (etape === 'videos') item.append(element('small', 'Estimation indicative · environ 1 h'));
        return item;
    });
    id('combats').replaceChildren(...(items.length ? items : [element('li', 'C’est calme en coulisses.')]));
    chronos();
}

function chronos() {
    const delta = (performance.now() - demandeA) / 1000;
    id('combats').querySelectorAll('.chrono').forEach((noeud, i) => {
        noeud.textContent = `Dernière mise à jour du projet il y a ${heure(projet.demandes[i].age_s + delta)}`;
    });
}

function dessinerEnergie() {
    const canvas = id('energie');
    const energie = projet?.analyse.energie;
    const valeurs = liste(energie?.valeurs);
    canvas.hidden = !valeurs.length;
    if (!valeurs.length || vue !== 'aventure') return;
    const rect = canvas.getBoundingClientRect();
    if (!rect.width) return;
    canvas.width = rect.width * devicePixelRatio;
    canvas.height = rect.height * devicePixelRatio;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const { width, height } = canvas;
    const pas = energie.pas_s > 0 ? energie.pas_s : .1;
    const fin = Math.max(pas * valeurs.length, imagePlans.at(-1)?.fin ?? 0);
    ctx.strokeStyle = '#9b77bc';
    for (const plan of imagePlans) {
        const x = width * plan.debut / fin;
        ctx.beginPath();
        ctx.moveTo(x, 0);
        ctx.lineTo(x, height);
        ctx.stroke();
    }
    ctx.beginPath();
    valeurs.forEach((valeur, i) => {
        const niveau = Number.isFinite(valeur) ? Math.min(1, Math.max(0, valeur)) : 0;
        ctx.lineTo(width * i * pas / fin, height * (.9 - .8 * niveau));
    });
    ctx.lineWidth = 2 * devicePixelRatio;
    ctx.strokeStyle = '#6230a0';
    ctx.stroke();
}

function afficherFrise() {
    const tempo = projet.analyse.tempo_bpm;
    id('analyse').textContent = typeof tempo === 'number' && tempo > 0 ? `Tempo · ${formatNombre.format(tempo)} BPM`
        : projet.analyse.methode === 'attaques' ? 'Découpage guidé par les attaques musicales.' : '';
    const frise = id('frise');
    const numeros = new Set(imagePlans.map(plan => plan.n));
    for (const [numero, carte] of cartesFrise) {
        if (numeros.has(numero)) continue;
        carte.action.remove();
        cartesFrise.delete(numero);
    }
    if (!imagePlans.length) {
        if (!frise.firstChild) frise.append(element('p', 'Le découpage apparaîtra ici.'));
    } else {
        frise.querySelector(':scope > p')?.remove();
        imagePlans.forEach((plan, index) => {
            let carte = cartesFrise.get(plan.n);
            if (!carte) {
                const action = bouton(null, () => {
                    afficherVue('cinema');
                    choisirPlan(plan.n);
                });
                carte = { action, bornes: element('span'), transition: element('small') };
                action.append(carte.bornes, carte.transition);
                cartesFrise.set(plan.n, carte);
            }
            const source = plan.image ? url(plan.image) : null;
            if (carte.source !== source) {
                carte.action.querySelector('img')?.remove();
                if (plan.image) carte.action.prepend(image(plan.image));
                carte.source = source;
            }
            carte.bornes.textContent = `Plan ${plan.n} · ${formatNombre.format(plan.debut)}–${formatNombre.format(plan.fin)} s`;
            carte.transition.textContent = texte(plan.transition?.type).replaceAll('_', ' ') || 'Fin';
            if (frise.children[index] !== carte.action) frise.insertBefore(carte.action, frise.children[index] ?? null);
        });
    }
    dessinerEnergie();
}

function ligneDocument(cible, titre, contenu) {
    if (!contenu) return;
    cible.append(element('h4', titre), element('p', contenu, 'texte'));
}

function documentStructure(cible, donnees, relatif) {
    const plans = liste(donnees?.plans).filter(plan => Number.isInteger(plan?.n));
    for (const plan of plans) {
        const section = element('section');
        const horaire = Number.isFinite(plan.debut) && Number.isFinite(plan.fin)
            ? ` · ${formatNombre.format(plan.debut)}–${formatNombre.format(plan.fin)} s` : '';
        section.append(element('h4', `Plan ${plan.n}${horaire}`));
        if (texte(plan.description)) section.append(element('p', plan.description, 'texte'));
        ligneDocument(section, 'Transition', texte(plan.transition?.type).replaceAll('_', ' '));
        ligneDocument(section, 'Image', texte(plan.image));
        ligneDocument(section, 'Mouvement', texte(plan.mouvement));
        ligneDocument(section, 'À éviter', texte(plan.negatif));
        cible.append(section);
    }
    if (relatif === '03_style/style.json') {
        ligneDocument(cible, 'Style', texte(donnees?.nom));
        ligneDocument(cible, 'Description', texte(donnees?.description));
        ligneDocument(cible, 'Prompt de style', texte(donnees?.bloc_prompt));
    }
    return cible.childElementCount > 0;
}

function documentMarkdown(cible, contenu) {
    let code = false;
    let lignes = [];
    function vider() {
        if (lignes.length) cible.append(element(code ? 'pre' : 'p', lignes.join('\n'), 'texte'));
        lignes = [];
    }
    for (const ligne of contenu.split(/\r?\n/)) {
        if (ligne.trimStart().startsWith('```')) {
            vider();
            code = !code;
        } else if (!code && /^#{1,6}\s/.test(ligne)) {
            vider();
            cible.append(element('h4', ligne.replace(/^#+\s+/, '')));
        } else if (!code && !ligne.trim()) {
            vider();
        } else {
            lignes.push(ligne);
        }
    }
    vider();
}

function documentConsultable(fichier) {
    const lecture = element('details');
    const cible = element('div');
    lecture.append(element('summary', 'Lire le document'), cible);
    let charge = false;
    lecture.addEventListener('toggle', async () => {
        if (!lecture.open || charge) return;
        charge = true;
        cible.textContent = 'Chargement…';
        try {
            const reponse = await fetch(url(fichier));
            if (!reponse.ok) throw new Error();
            cible.replaceChildren();
            if (fichier.type === 'texte') {
                documentMarkdown(cible, await reponse.text());
            } else {
                const donnees = await reponse.json();
                if (!documentStructure(cible, donnees, fichier.relatif)) {
                    cible.append(element('pre', JSON.stringify(donnees, null, 2), 'texte'));
                }
            }
        } catch {
            charge = false;
            cible.textContent = 'Document indisponible. Refermez puis rouvrez pour réessayer.';
        }
    });
    return lecture;
}

function ficheFichier(fichier, cle) {
    const fiche = element('article', null, 'fiche');
    const nom = fichier.relatif.split('/').slice(1).join('/');
    const titre = fichier.relatif === '03_style/moodboard.png' ? 'Planche d’ambiance'
        : fichier.relatif === '05_analyse/analyse.png' ? 'Graphique d’analyse' : nom;
    fiche.append(element('h3', titre), element('small', `${taille(fichier.taille)} · ${date.format(new Date(fichier.date))}`));
    if (fichier.type === 'image') {
        const action = bouton(null, () => ouvrirImages(cle, fichier.id));
        action.setAttribute('aria-label', `Agrandir ${fichier.nom}`);
        action.append(image(fichier));
        fiche.prepend(action);
    } else if (fichier.type === 'audio' || fichier.type === 'video') {
        const media = element(fichier.type === 'audio' ? 'audio' : 'video');
        media.controls = true;
        media.playsInline = true;
        media.preload = 'none';
        media.src = url(fichier);
        media.setAttribute('aria-label', titre);
        fiche.append(media);
        if (fichier.type === 'audio') fiche.classList.add('prise');
    } else {
        fiche.classList.add('document');
        fiche.append(documentConsultable(fichier));
    }
    const lien = element('a', 'Ouvrir le fichier');
    lien.href = url(fichier);
    lien.target = '_blank';
    lien.rel = 'noopener';
    fiche.append(lien);
    return fiche;
}

function enLecture(cible) {
    return [...cible.querySelectorAll('audio, video')].some(media => !media.paused && !media.ended);
}

function afficherCoffres() {
    for (const [cle, nom] of Object.entries(etapes)) {
        const fichiers = projet.fichiers[cle];
        if (!coffres.has(cle)) {
            const coffre = element('details', null, 'coffre');
            const titre = element('summary');
            const grille = element('div', null, 'fichiers');
            const contenu = element('div', null, 'contenu-coffre');
            contenu.append(grille);
            coffre.append(titre, contenu);
            coffres.set(cle, { coffre, titre, grille, fiches: new Map() });
            id('coffres').append(coffre);
        }
        const { titre, grille, fiches } = coffres.get(cle);
        const bilan = `${nom} · ${fichiers.length} fichier${fichiers.length === 1 ? '' : 's'}`;
        if (titre.textContent !== bilan) titre.textContent = bilan;
        const presents = new Map(fichiers.map(fichier => [fichier.id, fichier]));
        for (const [identifiant, fiche] of fiches) {
            if (presents.get(identifiant)?.version !== fiche.version && !enLecture(fiche.noeud)) {
                fiche.noeud.remove();
                fiches.delete(identifiant);
            }
        }
        for (const fichier of fichiers) {
            if (!fiches.has(fichier.id)) {
                const noeud = ficheFichier(fichier, cle);
                fiches.set(fichier.id, { version: fichier.version, noeud });
                grille.append(noeud);
            }
            const { noeud } = fiches.get(fichier.id);
            const prise = projet.choix.musique;
            const retenue = fichier.type === 'audio' && Boolean(prise)
                && fichier.relatif.startsWith('04_musique/prises/') && fichier.nom.replace(/\.[^.]+$/, '') === prise;
            if (retenue && !noeud.classList.contains('retenue')) noeud.prepend(element('strong', 'Prise retenue', 'badge-prise'));
            if (!retenue) noeud.querySelector('.badge-prise')?.remove();
            noeud.classList.toggle('retenue', retenue);
        }
        const vide = grille.querySelector('.coffre-vide');
        if (!fiches.size && !vide) {
            grille.append(element('p', cle === 'brief' ? 'Les réglages du brief figurent dans le carnet du projet.'
                : 'Le coffre est encore vide.', 'coffre-vide'));
        }
        if (fiches.size) vide?.remove();
    }
}

function ouvrirCoffre(cle) {
    afficherVue('tresors');
    const { coffre, titre } = coffres.get(cle);
    coffre.open = true;
    titre.focus({ preventScroll: true });
    coffre.scrollIntoView({ block: 'start' });
}

function ouvrirImages(cle, identifiant) {
    imagesOuvertes = projet.fichiers[cle].filter(fichier => fichier.type === 'image');
    imageActive = imagesOuvertes.findIndex(fichier => fichier.id === identifiant);
    if (imageActive < 0) return;
    afficherImage(0);
    id('visionneuse').showModal();
}

function afficherImage(delta) {
    const nombre = imagesOuvertes.length;
    if (!nombre) return;
    imageActive = (imageActive + delta + nombre) % nombre;
    const fichier = imagesOuvertes[imageActive];
    id('image-active').src = url(fichier);
    id('image-active').alt = fichier.nom;
    id('nom-image').textContent = fichier.nom;
    id('compteur-images').textContent = `${imageActive + 1} / ${nombre}`;
    id('precedent').disabled = id('suivant').disabled = nombre < 2;
}

function afficherVue(nom) {
    if (nom !== 'cinema') {
        arreterLecture();
        id('projection').querySelector('video')?.pause();
    }
    vue = nom;
    for (const onglet of onglets) {
        const actif = onglet.dataset.vue === nom;
        onglet.setAttribute('aria-pressed', actif);
        id(onglet.dataset.vue).hidden = !actif;
    }
    document.querySelector('.salle').classList.toggle('ouverte', nom === 'cinema');
    if (nom === 'aventure') dessinerEnergie();
    if (nom === 'cinema') afficherCinema();
}

function afficherCinema() {
    if (!projet) return;
    const musique = trouver('04_musique/musique.wav') ?? projet.fichiers.musique.find(fichier =>
        fichier.type === 'audio' && fichier.nom.replace(/\.[^.]+$/, '') === projet.choix.musique);
    const sourceAudio = musique ? url(musique) : null;
    const signature = projet.final ? url(projet.final) : JSON.stringify([sourceAudio,
        imagePlans.map(({ n, debut, fin, image: miniature, video }) => [n, debut, fin, miniature, video])]);
    if (signature === signatureCinema) {
        cinemaEnAttente = false;
        return;
    }
    if (lecture?.active || enLecture(id('projection'))) {
        cinemaEnAttente = true;
        return;
    }
    signatureCinema = signature;
    cinemaEnAttente = false;
    id('commande').hidden = Boolean(projet.final) || !imagePlans.length;
    if (projet.final || !imagePlans.length) {
        arreterLecture();
        lecture = null;
        id('projection').replaceChildren();
    }
    if (projet.final) {
        const video = element('video');
        video.controls = true;
        video.playsInline = true;
        video.preload = 'metadata';
        video.src = url(projet.final);
        video.setAttribute('aria-label', 'Clip final');
        video.addEventListener('pause', actualiserCinemaAuRepos);
        video.addEventListener('ended', actualiserCinemaAuRepos);
        id('projection').append(video);
        id('affiche').textContent = 'À l’affiche · Le clip final';
        return;
    }
    if (!imagePlans.length) {
        id('affiche').textContent = 'Le cinéma ouvrira dès les premiers plans.';
        id('projection').append(element('p', 'Écran en attente'));
        return;
    }
    id('affiche').textContent = musique ? 'Avant-première · Avec la musique retenue' : 'Avant-première · Sans bande-son';
    lecture ??= { index: -1, temps: imagePlans[0].debut, active: false, cadre: null, video: null, revision: 0 };
    if (sourceAudio !== lecture.sourceAudio) {
        lecture.audio = sourceAudio ? new Audio() : null;
        if (lecture.audio) {
            lecture.audio.preload = 'none';
            lecture.audio.src = sourceAudio;
        }
        lecture.sourceAudio = sourceAudio;
    }
    const precedent = lecture.plans?.[lecture.index];
    lecture.plans = imagePlans;
    lecture.fin = Math.max(...imagePlans.map(plan => plan.fin));
    id('plan').replaceChildren(...imagePlans.map(plan => {
        const option = element('option', `Plan ${plan.n}`);
        option.value = plan.n;
        return option;
    }));
    const temps = Math.min(lecture.temps, lecture.fin - .001);
    const index = indexPlan(lecture, temps);
    const courant = imagePlans[index];
    if (precedent?.n !== courant.n || precedent?.video?.version !== courant.video?.version
            || precedent?.image?.version !== courant.image?.version) {
        preparerPlan(lecture, index);
    } else {
        actualiserCommande(lecture, index);
    }
    positionner(lecture, temps);
}

function actualiserCinemaAuRepos() {
    if (cinemaEnAttente && vue === 'cinema') afficherCinema();
}

function actualiserCommande(session, index) {
    session.index = index;
    id('plan').value = session.plans[index].n;
    id('plan-precedent').disabled = index === 0;
    id('plan-suivant').disabled = index === session.plans.length - 1;
}

function preparerPlan(session, index) {
    session.video?.pause();
    actualiserCommande(session, index);
    const plan = session.plans[index];
    const ecran = id('projection');
    const secours = plan.image ? image(plan.image) : element('p', 'Ce plan attend encore son image.');
    if (plan.image) secours.loading = 'eager';
    ecran.replaceChildren(secours);
    session.video = null;
    if (!plan.video) return;
    const video = element('video');
    video.muted = true;
    video.playsInline = true;
    video.preload = 'auto';
    video.hidden = true;
    video.src = url(plan.video);
    video.setAttribute('aria-label', `Vidéo du plan ${plan.n}`);
    video.addEventListener('loadeddata', () => {
        if (lecture !== session || session.video !== video) return;
        video.hidden = false;
        secours.hidden = true;
        synchroniserVideo(session);
    }, { once: true });
    video.addEventListener('error', () => {
        if (session.video === video) session.video = null;
        video.remove();
        secours.hidden = false;
    }, { once: true });
    session.video = video;
    ecran.append(video);
}

function synchroniserVideo(session) {
    const video = session.video;
    if (!video || !Number.isFinite(video.duration)) return;
    const transition = session.plans[session.index - 1]?.transition?.duree_s;
    const preroll = Number.isFinite(transition) && transition > 0 ? transition / 2 : 0;
    const ecart = Math.max(0, session.temps - session.plans[session.index].debut) + preroll;
    const cible = Math.min(ecart, Math.max(0, video.duration - .035));
    if (Math.abs(video.currentTime - cible) > .18 || (!session.active && video.currentTime !== cible)) {
        video.currentTime = cible;
    }
    if (!session.active || ecart >= video.duration) video.pause();
    else if (video.paused && !video.seeking) video.play().catch(() => {});
}

function indexPlan(session, temps) {
    return Math.max(0, session.plans.findLastIndex(plan => plan.debut <= temps));
}

function positionner(session, temps) {
    session.temps = temps;
    const index = indexPlan(session, temps);
    if (index !== session.index) preparerPlan(session, index);
    synchroniserVideo(session);
}

function positionAudio(session) {
    if (!session.audio) return;
    session.audio.currentTime = session.temps;
}

function choisirPlan(numero) {
    if (!lecture) return;
    const plan = lecture.plans.find(p => p.n === numero);
    if (!plan) return;
    positionner(lecture, plan.debut);
    positionAudio(lecture);
    lecture.ancre = performance.now() - plan.debut * 1000;
}

function animerLecture(session, maintenant) {
    if (session !== lecture || !session.active) return;
    const temps = session.audio ? session.audio.currentTime : (maintenant - session.ancre) / 1000;
    if (temps >= session.fin || session.audio?.ended) {
        arreterLecture();
        if (lecture === session) choisirPlan(session.plans[0].n);
        actualiserCinemaAuRepos();
        return;
    }
    positionner(session, Math.max(0, temps));
    session.cadre = requestAnimationFrame(instant => animerLecture(session, instant));
}

function arreterLecture() {
    if (!lecture) return;
    lecture.revision += 1;
    lecture.active = false;
    cancelAnimationFrame(lecture.cadre);
    lecture.audio?.pause();
    lecture.video?.pause();
    id('lire').textContent = 'Lire';
}

async function basculerLecture() {
    const session = lecture;
    if (!session) return;
    if (session.active) {
        arreterLecture();
        actualiserCinemaAuRepos();
        return;
    }
    session.active = true;
    const revision = ++session.revision;
    id('lire').textContent = 'Pause';
    try {
        if (session.audio) {
            positionAudio(session);
            await session.audio.play();
        }
    } catch {
        if (session === lecture && revision === session.revision) {
            arreterLecture();
            id('affiche').textContent = 'Impossible de lire la bande-son. Relancez la lecture pour réessayer.';
        }
        return;
    }
    if (session !== lecture || revision !== session.revision) return;
    session.ancre = performance.now() - session.temps * 1000;
    id('affiche').textContent = session.audio ? 'Avant-première · Avec la musique retenue' : 'Avant-première · Sans bande-son';
    session.cadre = requestAnimationFrame(instant => animerLecture(session, instant));
}

function confettis() {
    if (mouvementReduit.matches) return;
    const canvas = id('confettis');
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    cancelAnimationFrame(animationConfettis);
    canvas.hidden = false;
    canvas.width = innerWidth;
    canvas.height = innerHeight;
    const couleurs = ['#9b56bf', '#ffb731', '#db5184', '#5a9f46', '#647de0'];
    const particules = Array.from({ length: 72 }, (_, i) => ({
        x: Math.random() * canvas.width, y: Math.random() * -canvas.height * .55,
        vitesse: 160 + Math.random() * 480, angle: Math.random() * 7, couleur: couleurs[i % couleurs.length],
    }));
    const depart = performance.now();
    function dessiner(instant) {
        const temps = (instant - depart) / 1000;
        if (temps > 1.9 || mouvementReduit.matches) {
            canvas.hidden = true;
            return;
        }
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        ctx.globalAlpha = Math.min(1, (1.9 - temps) * 3);
        for (const p of particules) {
            ctx.fillStyle = p.couleur;
            ctx.save();
            ctx.translate(p.x + Math.sin(temps * 4 + p.angle) * 26, p.y + temps * p.vitesse);
            ctx.rotate(p.angle + temps * 3);
            ctx.fillRect(0, 0, 6, 10);
            ctx.restore();
        }
        animationConfettis = requestAnimationFrame(dessiner);
    }
    animationConfettis = requestAnimationFrame(dessiner);
}

function jouerSon() {
    if (audioSurprise?.state !== 'running' || id('son').getAttribute('aria-pressed') !== 'true') return;
    [523.25, 659.25, 783.99].forEach((frequence, i) => {
        const note = audioSurprise.createOscillator();
        const volume = audioSurprise.createGain();
        const debut = audioSurprise.currentTime + i * .085;
        note.type = 'sine';
        note.frequency.value = frequence;
        volume.gain.setValueAtTime(.075, debut);
        volume.gain.exponentialRampToValueAtTime(.001, debut + .2);
        note.connect(volume).connect(audioSurprise.destination);
        note.start(debut);
        note.stop(debut + .21);
    });
}

async function lireApi(chemin) {
    const reponse = await fetch(chemin, { cache: 'no-store', signal: AbortSignal.timeout(9000) });
    if (reponse.status === 401) throw new Error('Session expirée. Revenez à la galerie pour vous reconnecter.');
    if (!reponse.ok) throw new Error('Le projet est temporairement indisponible.');
    return reponse.json();
}

function afficherEtat(message) {
    id('etat').textContent = message;
    id('etat').hidden = !message;
}

function changerProjet() {
    arreterLecture();
    lecture = null;
    signatureCinema = null;
    id('projection').replaceChildren();
    id('visionneuse').close();
    id('coffres').replaceChildren();
    coffres.clear();
}

async function actualiser() {
    if (chargement || document.hidden) return;
    chargement = true;
    let nomCharge;
    try {
        const projets = await lireApi('/api/clips');
        if (!projets.some(p => p.nom === choixProjet)) choixProjet = projets[0]?.nom ?? '';
        const signature = JSON.stringify(projets.map(p => [p.nom, p.titre]));
        if (projetsAffiches !== signature) {
            projetsAffiches = signature;
            id('projet').replaceChildren(...projets.map(p => {
                const option = element('option', p.titre);
                option.value = p.nom;
                return option;
            }));
        }
        id('projet').value = choixProjet;
        id('projet').disabled = !choixProjet;
        if (!choixProjet) {
            changerProjet();
            projet = null;
            id('studio').hidden = true;
            afficherEtat('Aucun projet de clip pour le moment.');
            return;
        }
        nomCharge = choixProjet;
        const donnees = await lireApi(`/api/clips/${encodeURIComponent(nomCharge)}`);
        if (nomCharge !== choixProjet) return;
        if (projet?.nom !== donnees.nom) changerProjet();
        projet = donnees;
        imagePlans = plansAvecImages();
        id('studio').hidden = false;
        afficherAventure();
        afficherCombats();
        afficherFrise();
        afficherCoffres();
        if (vue === 'cinema') afficherCinema();
        afficherEtat('');
    } catch (erreur) {
        afficherEtat(erreur instanceof Error ? erreur.message : 'Actualisation indisponible.');
    } finally {
        chargement = false;
        if (nomCharge && nomCharge !== choixProjet) actualiser();
    }
}

for (const onglet of onglets) onglet.addEventListener('click', () => afficherVue(onglet.dataset.vue));
id('projet').addEventListener('change', event => { choixProjet = event.target.value; actualiser(); });
id('lire').addEventListener('click', basculerLecture);
id('plan').addEventListener('change', event => choisirPlan(Number(event.target.value)));
id('plan-precedent').addEventListener('click', () => choisirPlan(lecture?.plans[lecture.index - 1]?.n));
id('plan-suivant').addEventListener('click', () => choisirPlan(lecture?.plans[lecture.index + 1]?.n));
id('fermer').addEventListener('click', () => id('visionneuse').close());
id('precedent').addEventListener('click', () => afficherImage(-1));
id('suivant').addEventListener('click', () => afficherImage(1));
id('visionneuse').addEventListener('keydown', event => {
    if (event.key === 'ArrowLeft') afficherImage(-1);
    if (event.key === 'ArrowRight') afficherImage(1);
});
id('image-active').addEventListener('touchstart', event => { departTactile = event.touches[0].clientX; }, { passive: true });
id('image-active').addEventListener('touchend', event => {
    const delta = event.changedTouches[0].clientX - departTactile;
    if (Math.abs(delta) > 45) afficherImage(delta < 0 ? 1 : -1);
}, { passive: true });
id('mascotte').addEventListener('click', () => {
    id('mascotte').dataset.humeur = 'surprise';
    id('parole').textContent = 'Psst… Chaque petit pas fait grandir le clip !';
    if (!souvenir('studio:mascotte', false)) {
        memoriser('studio:mascotte', true);
        confettis();
    }
    jouerSon();
});
id('son').addEventListener('click', async event => {
    const boutonSon = event.currentTarget;
    const actif = boutonSon.getAttribute('aria-pressed') !== 'true';
    if (actif) {
        try {
            audioSurprise ??= new AudioContext();
            await audioSurprise.resume();
        } catch {
            boutonSon.textContent = 'Sons indisponibles';
            return;
        }
    }
    boutonSon.setAttribute('aria-pressed', actif);
    boutonSon.textContent = actif ? 'Sons activés' : 'Sons coupés';
    if (actif) jouerSon();
});
window.addEventListener('resize', dessinerEnergie);
document.addEventListener('visibilitychange', () => { if (!document.hidden) actualiser(); });
setInterval(actualiser, 10000);
setInterval(() => { if (!document.hidden) chronos(); }, 1000);
actualiser();
