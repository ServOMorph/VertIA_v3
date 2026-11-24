import { deposer, extrait, initialiserFile, pluriel } from "/modules/image/static/file.js?v=5";

const SEED_MAX = 9007199254740991;

async function construire(form, statut) {
  const data = new FormData(form);
  const params = { prompt: data.get("prompt"), negatif: data.get("negatif"), mode: data.get("mode") };
  for (const cle of ["etapes", "seed"]) params[cle] = Number(data.get(cle));
  const nombre = Number(data.get("nombre"));
  if (!Number.isInteger(nombre) || nombre < 1) throw new Error("Le nombre d’images doit être un entier d’au moins 1.");
  if (params.seed + nombre - 1 > SEED_MAX) throw new Error("Graine trop grande pour ce nombre d’images.");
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
  return {
    capacite: "image.generer", libelle: "Image", unite: "image", params, nombre,
    extrait: extrait(params.prompt),
    resume: params.mode === "edit" ? `Références (${pluriel(params.references.length, "référence")})` : `Texte vers image ${params.largeur}×${params.hauteur}`,
  };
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
  initialiserFile({ form, construire });
}

initialiser();
