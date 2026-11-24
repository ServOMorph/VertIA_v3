export const EXTENSIONS = ["png", "jpg", "jpeg", "webp"];
const CLE_FILE = "vertia.file";
const CLE_LANCEES = "vertia.lancees";
const LANCEES_MAX = 500;
const deposes = new Map();
let suivis = 0;
const actives = new Set();
const DUREES_DEFAUT = { "image.generer": 360, "video.generer": 3600 };

function dureeEstimee(capacite) {
  const mesures = lire(`vertia.durees.${capacite}`);
  return mesures.length ? mesures.reduce((a, b) => a + b, 0) / mesures.length : DUREES_DEFAUT[capacite];
}

function memoriserDuree(capacite, secondes) {
  if (!(secondes > 5)) return;
  ecrire(`vertia.durees.${capacite}`, [...lire(`vertia.durees.${capacite}`), Math.round(secondes)].slice(-5));
}

function minutes(secondes) {
  const m = Math.max(1, Math.round(secondes / 60));
  return m >= 90 ? `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")}` : `${m} min`;
}

export async function requete(url, options = {}, etape = "requête", delai = 30000) {
  let response;
  try {
    response = await fetch(url, { signal: AbortSignal.timeout(delai), ...options });
  } catch (error) {
    if (error.name === "TimeoutError" || error.name === "AbortError") {
      throw new Error(`Le portail n'a pas répondu en ${delai / 1000} s (étape : ${etape}). Réessayez ; s'il reste bloqué, relevez l'heure et signalez-la.`);
    }
    throw new Error(`Le portail est injoignable (étape : ${etape}).`);
  }
  if (!response.ok) {
    const erreur = await response.json().catch(() => ({}));
    const detail = erreur.detail;
    throw new Error(typeof detail === "string" ? detail : detail?.message || `Erreur HTTP ${response.status}.`);
  }
  return response;
}

function lire(cle) {
  try {
    const valeur = JSON.parse(localStorage.getItem(cle));
    return Array.isArray(valeur) ? valeur : [];
  } catch {
    return [];
  }
}

function ecrire(cle, valeur) {
  localStorage.setItem(cle, JSON.stringify(valeur));
}

function trier(file) {
  const rang = (b) => (b.capacite === "video.generer" ? 1 : 0);
  return [...file].sort((a, b) => rang(a) - rang(b));
}

export function pluriel(n, mot) {
  return `${n} ${mot}${n > 1 ? "s" : ""}`;
}

export function extrait(texte) {
  const propre = texte.trim().replace(/\s+/g, " ");
  return propre.length > 40 ? `${propre.slice(0, 40)}…` : propre;
}

export async function deposer(fichier) {
  const cle = `${fichier.name}|${fichier.size}|${fichier.lastModified}`;
  if (deposes.has(cle)) return deposes.get(cle);
  const extension = fichier.name.split(".").pop().toLowerCase();
  if (!EXTENSIONS.includes(extension)) throw new Error("Format image non pris en charge.");
  if (fichier.size > 50 * 1024 ** 2) throw new Error("Un fichier dépasse 50 Mio.");
  const upload = await requete(`/api/v1/inbox?extension=${encodeURIComponent(extension)}`, {
    method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: fichier,
  }, `envoi de ${fichier.name}`, 120000);
  const nom = (await upload.json()).nom;
  deposes.set(cle, nom);
  return nom;
}

async function creerDemande(capacite, params) {
  const response = await requete("/api/v1/demandes", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session: "vertia", capacite, params }),
  }, "création de la demande");
  return (await response.json()).id;
}

async function suivre(id, capacite, statut) {
  const video = capacite === "video.generer";
  suivis += 1;
  let echecs = 0;
  try {
    while (true) {
      let etat;
      try {
        etat = await (await requete(`/api/v1/demandes/${encodeURIComponent(id)}`, {}, "suivi de la demande", 60000)).json();
        echecs = 0;
      } catch (error) {
        echecs += 1;
        if (echecs >= 6) throw error;
        await new Promise((resolve) => setTimeout(resolve, 5000));
        continue;
      }
      if (["livre", "valide"].includes(etat.etat)) return etat;
      if (etat.etat === "annule") throw new Error("Annulée.");
      if (["echec", "plafond"].includes(etat.etat)) {
        const messages = {
          gpu_occupe: "GPU occupé ou mémoire insuffisante. Réessayez plus tard.",
          pause: "Le GPU est en pause à la demande de l’utilisateur.",
          moteur: video ? "Échec du moteur vidéo." : "Échec du moteur image.",
        };
        throw new Error(messages[etat.motif_code] || etat.erreur || "Demande interrompue.");
      }
      if (etat.etat === "actif" && etat.updated) statut.debut = Date.parse(`${etat.updated.replace(" ", "T")}Z`);
      statut.textContent = etat.etat === "actif"
        ? (video ? "création vidéo en cours… environ 1 h pour 81 images." : "création en cours…")
        : "en attente du GPU…";
      await new Promise((resolve) => setTimeout(resolve, Math.max(1000, suivis * 100)));
    }
  } finally {
    suivis -= 1;
  }
}

function fichierUrl(id, index = 0) {
  return `/api/v1/demandes/${encodeURIComponent(id)}/fichiers/${index}`;
}

function cellule(entree) {
  const video = entree.capacite === "video.generer";
  const figure = document.createElement("figure");
  figure.className = "resultat";
  const legende = document.createElement("figcaption");
  legende.setAttribute("role", "status");
  legende.textContent = `${entree.prefixe} : en file…`;
  const media = document.createElement(video ? "video" : "img");
  if (video) {
    media.controls = true;
    media.preload = "metadata";
  } else {
    media.alt = `Image générée : ${entree.prefixe}`;
  }
  media.hidden = true;
  const liens = [];
  const lien = (texte) => {
    const a = document.createElement("a");
    a.hidden = true;
    a.textContent = texte;
    liens.push(a);
    return a;
  };
  const principal = lien(video ? "Télécharger le MP4" : "Télécharger le PNG");
  const meta = video ? lien("Télécharger les métadonnées") : null;
  const barre = document.createElement("progress");
  barre.max = 100;
  barre.value = 0;
  barre.hidden = true;
  barre.setAttribute("aria-label", `Progression estimée : ${entree.prefixe}`);
  const bouton = document.createElement("button");
  bouton.type = "button";
  bouton.textContent = "Annuler";
  bouton.setAttribute("aria-label", `Annuler : ${entree.prefixe}`);
  figure.append(media, barre, legende, ...liens, bouton);
  return { figure, media, legende, principal, meta, video, bouton, barre, actif: false, fraction: 0, ticker: null,
    capacite: entree.capacite, id: entree.id, prefixe: entree.prefixe };
}

async function suivreCellule(c, entree) {
  const estimation = dureeEstimee(c.capacite);
  const maj = () => {
    const ecoule = Math.max(0, (Date.now() - suivi.debut) / 1000);
    c.fraction = Math.min(0.95, ecoule / estimation);
    c.barre.value = Math.round(c.fraction * 100);
    const reste = estimation - ecoule;
    c.legende.textContent = `${c.prefixe} : création en cours, ${c.barre.value} % (estimation) · `
      + (reste > 0 ? `environ ${minutes(reste)} restantes` : "plus long que d’habitude");
    c.ui.majProgression();
  };
  const suivi = {
    debut: Date.now(),
    set textContent(texte) {
      c.actif = texte.startsWith("création");
      c.ui.majStatut();
      if (c.actif) {
        c.barre.hidden = false;
        if (!c.ticker) {
          c.ticker = setInterval(maj, 1000);
          maj();
        }
        return;
      }
      c.legende.textContent = `${c.prefixe} : ${texte}`;
    },
  };
  let ok = false;
  try {
    const etat = await suivre(entree.id, entree.capacite, suivi);
    memoriserDuree(c.capacite, etat.essais?.at(-1)?.duree);
    c.media.src = fichierUrl(entree.id);
    c.media.hidden = false;
    c.principal.href = fichierUrl(entree.id);
    c.principal.download = `${c.video ? "video" : "image"}_${entree.id}.${c.video ? "mp4" : "png"}`;
    c.principal.hidden = false;
    if (c.meta) {
      c.meta.href = fichierUrl(entree.id, 1);
      c.meta.download = `video_${entree.id}.json`;
      c.meta.hidden = false;
    }
    c.legende.textContent = `${c.prefixe} : terminée.`;
    ok = true;
    return true;
  } catch (error) {
    c.legende.textContent = `${c.prefixe} : ${error.message || "échec."}`;
    return false;
  } finally {
    clearInterval(c.ticker);
    c.ticker = null;
    c.actif = false;
    c.fraction = 0;
    c.barre.hidden = true;
    c.bouton.hidden = true;
    c.figure.dataset.fin = ok ? "ok" : "ko";
  }
}

async function annulerCellule(c) {
  c.bouton.disabled = true;
  c.legende.textContent = `${c.prefixe} : annulation…`;
  try {
    await requete(`/api/v1/demandes/${encodeURIComponent(c.id)}/annuler`, { method: "POST" }, "annulation", 120000);
  } catch (error) {
    c.bouton.disabled = false;
    c.legende.textContent = `${c.prefixe} : ${error.message}`;
  }
}

async function suivreEntrees(entrees, ui) {
  await Promise.allSettled(entrees.map(async (entree) => {
    const c = cellule(entree);
    c.ui = ui;
    ui.resultats.append(c.figure);
    ui.majHistorique();
    c.bouton.addEventListener("click", () => {
      if (c.actif && !confirm("Cette génération est en cours : l’annuler perd le travail déjà fait. Continuer ?")) return;
      annulerCellule(c);
    });
    actives.add(c);
    ui.majHistorique();
    await suivreCellule(c, entree);
    actives.delete(c);
    ui.majHistorique();
  }));
}

async function lancer(brouillons, ui) {
  const entrees = [];
  const total = brouillons.reduce((somme, b) => somme + b.nombre, 0);
  let erreur = "";
  try {
    for (const b of brouillons) {
      while (b.nombre > 0 && !ui.stop) {
        ui.statut.textContent = `Envoi de la demande ${entrees.length + 1} sur ${total}…`;
        const seed = b.params.seed;
        const id = await creerDemande(b.capacite, { ...b.params, seed });
        const entree = { id, capacite: b.capacite, prefixe: `${b.libelle} « ${b.extrait} » · graine ${seed}` };
        entrees.push(entree);
        ecrire(CLE_LANCEES, [...lire(CLE_LANCEES), entree].slice(-LANCEES_MAX));
        b.params.seed += 1;
        b.nombre -= 1;
      }
    }
  } catch (error) {
    erreur = `Envoi interrompu après ${pluriel(entrees.length, "demande")} : ${error.message || "portail injoignable."}`;
  }
  return { entrees, erreur };
}

export function initialiserFile({ form, construire }) {
  const statut = document.getElementById("generation-statut");
  const resultats = document.getElementById("resultats");
  const generer = form.querySelector("button[type=submit]");
  const mettre = document.getElementById("mettre-en-file");
  const liste = document.getElementById("file-liste");
  const vide = document.getElementById("file-vide");
  const lancerFile = document.getElementById("file-lancer");
  const viderFile = document.getElementById("file-vider");
  const effacer = document.getElementById("historique-effacer");
  const annulerTout = document.getElementById("annuler-tout");
  const progression = document.getElementById("progression-globale");
  const version = document.getElementById("version-page");
  if (version) version.textContent = "Page à jour (v5).";
  window.addEventListener("error", (e) => { statut.textContent = `Erreur dans la page : ${e.message}`; });
  window.addEventListener("unhandledrejection", (e) => { statut.textContent = `Erreur dans la page : ${e.reason?.message || e.reason}`; });
  for (const [ancienne, nouvelle] of [["vertia.image.lancees", CLE_LANCEES], ["vertia.image.file", CLE_FILE]]) {
    const reprises = lire(ancienne).map((x) => ({ capacite: "image.generer", libelle: "Image", unite: "image", ...x }));
    if (reprises.length) ecrire(nouvelle, [...lire(nouvelle), ...reprises]);
    localStorage.removeItem(ancienne);
  }
  const ui = {
    statut, resultats, remarque: "",
    stop: false,
    majHistorique: () => {
      effacer.hidden = !resultats.children.length;
      annulerTout.hidden = actives.size === 0;
      ui.majProgression();
      ui.majStatut();
    },
    majStatut: () => {
      const total = resultats.children.length;
      if (!total) return;
      const ok = resultats.querySelectorAll('figure[data-fin="ok"]').length;
      const ko = resultats.querySelectorAll('figure[data-fin="ko"]').length;
      const enCours = [...actives].filter((c) => c.actif).length;
      const attente = actives.size - enCours;
      const parties = [`${ok} terminée${ok > 1 ? "s" : ""}`];
      if (enCours) parties.push(`${enCours} en cours`);
      if (attente) parties.push(`${attente} en attente`);
      if (ko) parties.push(`${ko} en échec ou annulée${ko > 1 ? "s" : ""}`);
      statut.textContent = `${pluriel(total, "génération")} : ${parties.join(", ")}.${ui.remarque ? ` ${ui.remarque}` : ""}`;
    },
    majProgression: () => {
      const total = resultats.children.length;
      const faites = resultats.querySelectorAll("figure[data-fin]").length;
      const partiel = [...actives].reduce((somme, c) => somme + c.fraction, 0);
      progression.hidden = total === 0 || faites === total;
      progression.value = total ? Math.round(((faites + partiel) / total) * 100) : 0;
      progression.title = `${faites} sur ${total} terminée${faites > 1 ? "s" : ""}`;
    },
  };
  const occupe = (etat) => {
    for (const bouton of [generer, mettre, lancerFile, viderFile]) bouton.disabled = etat;
    if (!etat) rendreFile();
  };

  function rendreFile() {
    const file = lire(CLE_FILE);
    liste.replaceChildren(...file.map((b, index) => {
      const li = document.createElement("li");
      const texte = document.createElement("span");
      texte.textContent = `${b.libelle} · ${b.resume} · ${pluriel(b.nombre, b.unite)} · graine ${b.params.seed} · « ${b.extrait} »`;
      const retirer = document.createElement("button");
      retirer.type = "button";
      retirer.textContent = "Retirer";
      retirer.setAttribute("aria-label", `Retirer de la file : ${b.libelle} ${b.extrait}`);
      retirer.addEventListener("click", () => {
        ecrire(CLE_FILE, lire(CLE_FILE).filter((_, i) => i !== index));
        rendreFile();
      });
      li.append(texte, retirer);
      return li;
    }));
    const total = file.reduce((somme, b) => somme + b.nombre, 0);
    vide.hidden = file.length > 0;
    lancerFile.disabled = !file.length;
    viderFile.disabled = !file.length;
    lancerFile.textContent = file.length ? `Lancer la file (${pluriel(total, "génération")})` : "Lancer la file";
  }

  async function executer(brouillons, apresEnvoi) {
    ui.remarque = "";
    ui.stop = false;
    const { entrees, erreur } = await lancer(brouillons, ui);
    ui.remarque = erreur || (ui.stop ? "Envoi arrêté à votre demande." : "");
    apresEnvoi();
    if (!entrees.length) {
      statut.textContent = erreur || "Aucune demande envoyée.";
      return;
    }
    await suivreEntrees(entrees, ui);
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    occupe(true);
    statut.textContent = "Envoi…";
    try {
      await executer([await construire(form, statut)], () => occupe(false));
    } catch (error) {
      statut.textContent = error.message || "Le portail est injoignable.";
    } finally {
      occupe(false);
    }
  });

  mettre.addEventListener("click", async () => {
    if (!form.reportValidity()) return;
    occupe(true);
    statut.textContent = "Préparation…";
    try {
      const brouillon = await construire(form, statut);
      ecrire(CLE_FILE, trier([...lire(CLE_FILE), brouillon]));
      statut.textContent = `Ajouté à la file d’attente : ${pluriel(lire(CLE_FILE).length, "préparation")}. Rien n’est lancé tant que vous n’appuyez pas sur « Lancer la file ».`;
    } catch (error) {
      statut.textContent = error.message || "Le portail est injoignable.";
    } finally {
      occupe(false);
    }
  });

  lancerFile.addEventListener("click", async () => {
    const brouillons = trier(lire(CLE_FILE));
    if (!brouillons.length) return;
    occupe(true);
    try {
      await executer(brouillons, () => {
        ecrire(CLE_FILE, brouillons.filter((b) => b.nombre > 0));
        occupe(false);
      });
    } catch (error) {
      ecrire(CLE_FILE, brouillons.filter((b) => b.nombre > 0));
      statut.textContent = error.message || "Le portail est injoignable.";
      occupe(false);
    }
  });

  viderFile.addEventListener("click", () => {
    ecrire(CLE_FILE, []);
    rendreFile();
  });

  annulerTout.addEventListener("click", async () => {
    const cibles = [...actives];
    if (!confirm(`Annuler ${pluriel(cibles.length, "génération")} en cours ou en attente${cibles.some((c) => c.actif) ? " (dont celle en cours, dont le travail déjà fait sera perdu)" : ""} ?`)) return;
    ui.stop = true;
    annulerTout.disabled = true;
    for (const c of cibles.sort((a, b) => Number(a.actif) - Number(b.actif))) {
      if (actives.has(c)) await annulerCellule(c);
    }
    annulerTout.disabled = false;
  });

  effacer.addEventListener("click", () => {
    ecrire(CLE_LANCEES, []);
    resultats.replaceChildren();
    statut.textContent = "Résultats effacés de l’affichage (les demandes en cours continuent).";
    ui.majHistorique();
  });

  rendreFile();
  ui.majHistorique();
  const historique = lire(CLE_LANCEES);
  if (historique.length) suivreEntrees(historique, ui);
}
