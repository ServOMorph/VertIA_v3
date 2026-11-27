import { deposer, extrait, initialiserFile, pluriel } from "/modules/image/static/file.js?v=5";

async function construire(form) {
  const data = new FormData(form);
  const params = Object.fromEntries(data);
  delete params.image;
  const nombre = Number(params.nombre);
  delete params.nombre;
  for (const key of ["seed", "images"]) params[key] = Number(params[key]);
  if (!Number.isInteger(nombre) || nombre < 1) throw new Error("Le nombre de vidéos doit être un entier d’au moins 1.");
  if (params.seed + nombre - 1 > 2147483647) throw new Error("Graine trop grande pour ce nombre de vidéos.");
  if (params.etapes === "") delete params.etapes;
  else params.etapes = Number(params.etapes);
  if (params.mode === "i2v") {
    const source = data.get("image");
    if (!source || !source.size) throw new Error("Une image est requise en i2v.");
    params.image = await deposer(source);
  }
  return {
    capacite: "video.generer", libelle: "Vidéo", unite: "vidéo", params, nombre,
    extrait: params.prompt.trim() ? extrait(params.prompt) : "mouvement par défaut",
    resume: `${params.mode === "i2v" ? "Image vers vidéo" : "Texte vers vidéo"} · ${pluriel(params.images, "image")} · ${params.resolution}`,
  };
}

function initialiser() {
  const form = document.getElementById("generation");
  const mode = form.elements.namedItem("mode");
  const image = form.elements.namedItem("image");
  mode.addEventListener("change", () => {
    const i2v = mode.value === "i2v";
    document.getElementById("image-champ").hidden = !i2v;
    image.disabled = !i2v;
    image.required = i2v;
  });
  initialiserFile({ form, construire });
}

initialiser();
