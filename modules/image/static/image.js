const EXTENSIONS = ["png", "jpg", "jpeg", "webp"];

async function requete(url, options = {}, etape = "requête", delai = 30000) {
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

async function demande(params, statut) {
  const response = await requete("/api/v1/demandes", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session: "vertia", capacite: "image.generer", params }),
  }, "création de la demande");
  const { id } = await response.json();
  while (true) {
    const etat = await (await requete(`/api/v1/demandes/${encodeURIComponent(id)}`, {}, "suivi de la demande", 60000)).json();
    if (["livre", "valide"].includes(etat.etat)) return id;
    if (["echec", "annule", "plafond"].includes(etat.etat)) {
      const messages = {
        gpu_occupe: "GPU occupé ou mémoire insuffisante. Réessayez plus tard.",
        pause: "Le GPU est en pause à la demande de l’utilisateur.",
        moteur: "Échec du moteur image.",
      };
      throw new Error(messages[etat.motif_code] || etat.erreur || "Demande interrompue.");
    }
    statut.textContent = etat.etat === "actif" ? "Création de l’image en cours…" : "En attente du GPU…";
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
}

async function deposer(fichier) {
  const extension = fichier.name.split(".").pop().toLowerCase();
  if (!EXTENSIONS.includes(extension)) throw new Error("Format image non pris en charge.");
  if (fichier.size > 50 * 1024 ** 2) throw new Error("Un fichier dépasse 50 Mio.");
  const upload = await requete(`/api/v1/inbox?extension=${encodeURIComponent(extension)}`, {
    method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: fichier,
  }, `envoi de ${fichier.name}`, 120000);
  return (await upload.json()).nom;
}

function initialiser() {
  const form = document.getElementById("generation");
  const mode = form.elements.namedItem("mode");
  const references = form.elements.namedItem("references");
  const apercus = document.getElementById("apercus");
  function majMode() {
    const edit = mode.value === "edit";
    document.getElementById("references-champ").hidden = !edit;
    document.getElementById("taille-note").hidden = !edit;
    document.getElementById("largeur-champ").hidden = edit;
    document.getElementById("hauteur-champ").hidden = edit;
    references.disabled = !edit;
    references.required = edit;
  }
  mode.addEventListener("change", majMode);
  references.addEventListener("change", () => {
    apercus.replaceChildren();
    for (const fichier of [...references.files].slice(0, 3)) {
      const img = document.createElement("img");
      img.alt = fichier.name;
      img.src = URL.createObjectURL(fichier);
      img.addEventListener("load", () => URL.revokeObjectURL(img.src), { once: true });
      apercus.append(img);
    }
  });
  majMode();
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const bouton = form.querySelector("button[type=submit]");
    const statut = document.getElementById("generation-statut");
    const resultat = document.getElementById("resultat");
    const lien = document.getElementById("image-telecharger");
    bouton.disabled = true;
    statut.textContent = "Envoi…";
    resultat.hidden = true;
    resultat.removeAttribute("src");
    lien.hidden = true;
    try {
      const data = new FormData(form);
      const params = { prompt: data.get("prompt"), negatif: data.get("negatif"), mode: data.get("mode") };
      for (const cle of ["etapes", "seed"]) params[cle] = Number(data.get(cle));
      if (params.mode === "edit") {
        const fichiers = data.getAll("references").filter((fichier) => fichier.size);
        if (!fichiers.length) throw new Error("Au moins une image de référence est requise.");
        if (fichiers.length > 3) throw new Error("Trois images de référence au maximum.");
        params.references = [];
        for (const [index, fichier] of fichiers.entries()) {
          statut.textContent = `Envoi de la référence ${index + 1} sur ${fichiers.length}…`;
          params.references.push(await deposer(fichier));
        }
      } else {
        for (const cle of ["largeur", "hauteur"]) params[cle] = Number(data.get(cle));
      }
      const id = await demande(params, statut);
      const url = `/api/v1/demandes/${encodeURIComponent(id)}/fichiers/0`;
      resultat.src = url;
      resultat.hidden = false;
      lien.href = url;
      lien.download = "image_1.png";
      lien.hidden = false;
      statut.textContent = "Terminé.";
    } catch (error) {
      statut.textContent = error.message || "Le portail est injoignable.";
    } finally {
      bouton.disabled = false;
    }
  });
}

initialiser();
