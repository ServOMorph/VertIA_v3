"""Production, suivi et contrôle des images et vidéos de plan."""

from contextlib import contextmanager
import sys
import time

from PIL import Image, ImageDraw, ImageOps

from .etapes import police, sauver_png
from .plans import PLANS, lire_json, reel
from .portail import preparer_inbox
from .projet import ErreurClip, copier_atomiquement, empreinte, empreinte_fichier
from .prompts import PROMPTS


DELAI_VIDEO = 28800
TAILLE_VIDEO = (480, 832)
FORMATS = {'images': ('08_images', 'png', 'image.generer'),
           'videos': ('09_videos', 'mp4', 'video.generer')}


def relatif_media(etape, n, *, sous_dossier='', suffixe=''):
    dossier, extension, _ = FORMATS[etape]
    return f'{dossier}/{sous_dossier}plan_{n:02d}{suffixe}.{extension}'


def cle_media(etape, n):
    return f'{etape}.plan.{n}'


def registre(projet, etape):
    return projet.donnees.setdefault(etape, {})


def fiche_media(projet, etape, n):
    return registre(projet, etape).setdefault(str(n), {})


def plan_selection(plans, numeros):
    if numeros is None:
        return plans
    attendus = {p['n'] for p in plans}
    if not numeros or any(type(n) is not int or n not in attendus for n in numeros):
        raise ErreurClip('La sélection contient un numéro de plan inconnu.')
    index = {p['n']: p for p in plans}
    return [index[n] for n in dict.fromkeys(numeros)]


def donnees_visuelles(projet, etape):
    projet.exiger_parents(etape)
    plans = lire_json(projet.chemin(PLANS))['plans']
    prompts = {p['n']: p for p in lire_json(projet.chemin(PROMPTS))['plans']}
    return plans, prompts


def chemin_archive(etape, n, digest):
    return relatif_media(etape, n, sous_dossier='anciennes/', suffixe=f'_{digest}')


def localiser(projet, etape, n, digest):
    if not digest:
        return None
    for relatif in (relatif_media(etape, n), chemin_archive(etape, n, digest)):
        if projet.fichier_intact(relatif, digest):
            return projet.chemin(relatif)
    return None


def perimer(projet, etape):
    if projet.etapes[etape]['etat'] == 'fait':
        projet.etapes[etape]['etat'] = 'perime'
        projet.actualiser()


def retenir(projet, etape, n, fiche, source, resultat):
    relatif = relatif_media(etape, n)
    destination = projet.chemin(relatif)
    digest = resultat['sha256']
    if fiche.get('courante') != resultat and destination.is_file():
        precedent = empreinte_fichier(destination)
        archive = chemin_archive(etape, n, precedent)
        if not projet.fichier_intact(archive, precedent):
            copier_atomiquement(destination, projet.chemin(archive))
    if not projet.fichier_intact(relatif, digest):
        copier_atomiquement(source, destination)
    fiche['courante'] = resultat
    projet.sauver()
    return destination


@contextmanager
def ouvrir_png(chemin):
    try:
        with Image.open(chemin, formats=['PNG']) as image:
            image.load()
            yield image
    except (OSError, ValueError, Image.DecompressionBombError):
        raise ErreurClip('Une image PNG de plan est illisible.', 1) from None


def verifier_livraison(etape, chemin):
    if etape == 'images':
        with ouvrir_png(chemin):
            pass
    else:
        with chemin.open('rb') as fichier:
            if b'ftyp' not in fichier.read(12):
                raise ErreurClip('Le portail n’a pas livré un MP4 lisible.', 1)


def livrer(projet, portail, etape, n, fiche, selection, params, enregistrer, *, essais, delai=None):
    cle = cle_media(etape, n)
    relatif = relatif_media(etape, n, sous_dossier='.livraison/')
    _, _, capacite = FORMATS[etape]

    def apres_copie(chemin):
        try:
            verifier_livraison(etape, chemin)
        except ErreurClip:
            projet.demandes.pop(cle, None)
            projet.sauver()
            raise
        resultat = dict(selection, sha256=empreinte_fichier(chemin))
        demande = projet.demandes.get(cle, {})
        soumis = demande.get('soumis_a')
        if soumis is not None:
            durees = projet.donnees.setdefault('durees', {}).setdefault(cle, {})
            livre = demande.get('livre_a', time.time())
            durees.setdefault(resultat['empreinte'], round(max(0, livre - soumis), 3))
        enregistrer(resultat)
        annexe = chemin.with_suffix('.json')
        if annexe.is_file():
            destination = projet.chemin(relatif_media(etape, n)).with_suffix('.json')
            copier_atomiquement(annexe, destination)
        retenir(projet, etape, n, fiche, chemin, resultat)

    options = {} if delai is None else {'delai': delai}
    chemin = portail.produire(projet, cle, capacite, params, relatif,
                              essais=essais, apres_copie=apres_copie, **options)
    chemin.unlink(missing_ok=True)
    chemin.with_suffix('.json').unlink(missing_ok=True)
    return projet.chemin(relatif_media(etape, n))


def produire_lot(plans, produire, terminer):
    chemins, echecs = [], []
    for plan in plans:
        try:
            chemins.append(produire(plan))
        except (ErreurClip, OSError) as exc:
            if isinstance(exc, OSError):
                exc = ErreurClip('Un fichier du plan est inaccessible.', 1)
            n = plan['n']
            if exc.code in (7, 9):
                raise ErreurClip(f'Plan {n} : {exc}', exc.code) from None
            echecs.append((n, exc.code))
            print(f'Plan {n} : {exc}', file=sys.stderr)
    try:
        terminer()
    except (ErreurClip, OSError):
        if not echecs:
            raise
        print('La mise à jour des fichiers de contrôle a échoué.', file=sys.stderr)
    if echecs:
        numeros = ', '.join(str(n) for n, _ in echecs)
        raise ErreurClip(f'{len(chemins)} plan(s) traité(s). Échec pour les plans {numeros}.', echecs[0][1])
    return chemins


def reference_image(projet, n):
    courant = fiche_media(projet, 'images', n).get('courante', {})
    digest = courant.get('sha256')
    if not projet.fichier_intact(relatif_media('images', n), digest):
        raise ErreurClip('L’image du plan de référence est introuvable ou a été modifiée.')
    return dict(n=n, sha256=digest)


def produire_image(projet, portail, n, prompt, graine, reference):
    etape = 'images'
    fiche = fiche_media(projet, etape, n)
    cle = cle_media(etape, n)
    demande = projet.demandes.get(cle)
    precedente = fiche.get('tentative') if demande else fiche.get('courante')
    precedente = precedente or {}
    seed = graine if graine is not None else precedente.get('graine', projet.reglages['graine'] + n)
    ref = reference if reference is not None else precedente.get('reference')
    version = empreinte(prompt)
    modele = projet.modele_images
    if modele and ref is not None:
        raise ErreurClip('Z-Image ne prend pas d’image de référence. Retirez « --reference ».')
    signature = empreinte([version, seed, ref, modele] if modele else [version, seed, ref])
    selection = dict(version=version, empreinte=signature, graine=seed, reference=ref)
    variantes = fiche.setdefault('versions', {}).setdefault(version, {})
    if demande and (not precedente or precedente['empreinte'] != signature):
        raise ErreurClip('Une demande image est déjà suivie avec d’autres paramètres.')
    candidat = variantes.get(signature)
    if not demande and candidat:
        chemin = localiser(projet, etape, n, candidat['sha256'])
        if chemin is not None:
            if fiche.get('courante') == candidat and chemin == projet.chemin(relatif_media(etape, n)):
                return chemin
            perimer(projet, etape)
            return retenir(projet, etape, n, fiche, chemin, candidat)
    if candidat is None and len(variantes) >= 3:
        raise ErreurClip('Trois variantes d’image existent déjà pour cette version du prompt.', 11)

    params = dict(prompt=prompt['image'], negatif=prompt['negatif'], largeur=768, hauteur=1344, seed=seed)
    if modele:
        params['modele'] = modele
    if ref is not None:
        source = localiser(projet, etape, ref['n'], ref['sha256'])
        if source is None:
            raise ErreurClip('L’image de référence retenue est introuvable ou a été modifiée.')
        params.update(mode='edit', references=[preparer_inbox(source)])
    perimer(projet, etape)
    fiche['tentative'] = selection
    projet.sauver()
    return livrer(projet, portail, etape, n, fiche, selection, params,
                  lambda resultat: variantes.update({signature: resultat}), essais=3)


def image_a_jour(projet, n, prompt):
    fiche = registre(projet, 'images').get(str(n), {}).get('courante', {})
    relatif = relatif_media('images', n)
    if (fiche.get('version') == empreinte(prompt) and cle_media('images', n) not in projet.demandes
            and projet.fichier_intact(relatif, fiche.get('sha256'))):
        return relatif
    return None


def planche_images(projet, plans, prompts):
    largeur, hauteur = 150, 240
    colonnes = min(len(plans), 6)
    lignes = (len(plans) + colonnes - 1) // colonnes
    planche = Image.new('RGB', (colonnes * largeur, lignes * hauteur), '#17181d')
    dessin = ImageDraw.Draw(planche)
    fonte = police('Inter', 13, repli=True)
    for i, plan in enumerate(plans):
        n = plan['n']
        x, y = i % colonnes * largeur, i // colonnes * hauteur
        relatif = image_a_jour(projet, n, prompts[n])
        if relatif:
            with ouvrir_png(projet.chemin(relatif)) as image:
                vignette = ImageOps.contain(image.convert('RGB'), (largeur - 8, hauteur - 36),
                                           method=Image.Resampling.LANCZOS)
            planche.paste(vignette, (x + (largeur - vignette.width) // 2, y + 4))
        else:
            dessin.text((x + 6, y + 8), 'Image à produire', font=fonte, fill='white')
        dessin.text((x + 6, y + hauteur - 27), f'{n:02d}   {plan["debut"]:.2f}–{plan["fin"]:.2f} s',
                     font=fonte, fill='white')
    destination = projet.chemin('08_images/planche.png')
    sauver_png(planche, destination)
    return destination


def produire_images(projet, portail, numeros=None, *, graine=None, reference=None):
    plans, prompts = donnees_visuelles(projet, 'images')
    selection = plan_selection(plans, numeros)
    if reference is not None and projet.modele_images:
        raise ErreurClip('Z-Image ne prend pas d’image de référence. Retirez « --reference ».')
    if graine is not None and (type(graine) is not int or not 0 <= graine < 2**53):
        raise ErreurClip('La graine d’image doit être un entier entre 0 et 9007199254740991.')
    if reference is not None:
        plan_selection(plans, [reference])
        suivies = {}
        for plan in selection:
            n = plan['n']
            if cle_media('images', n) in projet.demandes:
                ref = fiche_media(projet, 'images', n).get('tentative', {}).get('reference')
                if ref and ref['n'] == reference:
                    suivies[n] = ref
        nouvelle = reference_image(projet, reference) if len(suivies) < len(selection) else None
    else:
        suivies, nouvelle = {}, None
    def produire(plan):
        n = plan['n']
        return produire_image(projet, portail, n, prompts[n], graine, suivies.get(n, nouvelle))

    produire_lot(selection, produire, lambda: planche_images(projet, plans, prompts))
    return projet.chemin('08_images/planche.png')


def valider_images(projet):
    plans, prompts = donnees_visuelles(projet, 'images')
    fichiers = [image_a_jour(projet, p['n'], prompts[p['n']]) for p in plans]
    manquants = [str(p['n']) for p, fichier in zip(plans, fichiers) if not fichier]
    if manquants:
        raise ErreurClip(f'Images manquantes ou périmées pour les plans {", ".join(manquants)}.')
    projet.terminer('images', fichiers)


def base_video(projet, plan, prompt):
    n = plan['n']
    relatif = relatif_media('images', n)
    digest = projet.etapes['images']['fichiers'][relatif]
    graine = (projet.reglages['graine'] + n) % 2**31
    return empreinte([digest, plan['images'], prompt['mouvement'], prompt['negatif'], graine]), digest, graine


def preparer_image_video(projet, n, digest):
    relatif = relatif_media('images', n)
    if not projet.fichier_intact(relatif, digest):
        raise ErreurClip(f'L’image validée du plan {n} est introuvable ou a été modifiée.')
    dossier = projet.chemin('09_videos/.livraison')
    destination = dossier / f'depart_{digest}.png'
    with ouvrir_png(projet.chemin(relatif)) as image:
        recadree = ImageOps.fit(image.convert('RGB'), TAILLE_VIDEO, method=Image.Resampling.LANCZOS)
    sauver_png(recadree, destination)
    nom = preparer_inbox(destination)
    destination.unlink()
    return nom


def produire_video(projet, portail, plan, prompt, *, refaire, delai):
    n = plan['n']
    etape = 'videos'
    fiche = fiche_media(projet, etape, n)
    cle = cle_media(etape, n)
    demande = projet.demandes.get(cle)
    base, digest, graine = base_video(projet, plan, prompt)
    versions = fiche.setdefault('versions', {})
    tentative = versions.get(base)
    if demande and (tentative is None or fiche.get('en_cours') != base):
        raise ErreurClip('Une demande vidéo est déjà suivie pour d’autres entrées.')
    if demande and refaire and tentative['essai'] == 0:
        raise ErreurClip('Reprenez la demande vidéo en cours avant de lancer un nouvel essai.')
    if not demande and not refaire and tentative and tentative['etat'] != 'a_soumettre':
        candidat = tentative.get('resultat', {})
        chemin = localiser(projet, etape, n, candidat.get('sha256'))
        if chemin is None:
            raise ErreurClip(f'L’essai vidéo est épuisé pour ce plan. Utilisez « --refaire {n} ».', 11)
        if fiche.get('courante') == candidat and chemin == projet.chemin(relatif_media(etape, n)):
            return chemin
        perimer(projet, etape)
        return retenir(projet, etape, n, fiche, chemin, candidat)
    if not demande and (tentative is None or (refaire and tentative['etat'] != 'a_soumettre')):
        essai = 0 if tentative is None else tentative['essai']
        tentative = dict(essai=essai + int(refaire), etat='a_soumettre')

    image = preparer_image_video(projet, n, digest)
    essai = tentative['essai']
    params = dict(mode='i2v', image=image, prompt=prompt['mouvement'], negatif=prompt['negatif'],
                  images=plan['images'], resolution='480x832', seed=(graine + 1000 * essai) % 2**31)
    selection = dict(version=base, empreinte=empreinte([base, essai]), essai=essai)
    perimer(projet, etape)
    fiche['en_cours'] = base
    versions[base] = tentative
    tentative['etat'] = 'lance'
    projet.sauver()

    def enregistrer(resultat):
        tentative.update(etat='livre', resultat=resultat)

    try:
        return livrer(projet, portail, etape, n, fiche, selection, params, enregistrer, essais=1, delai=delai)
    except ErreurClip as exc:
        if exc.code in (4, 7, 8, 10) and cle not in projet.demandes:
            tentative['etat'] = 'a_soumettre'
            projet.sauver()
        raise


def video_a_jour(projet, plan, prompt):
    n = plan['n']
    base, _, _ = base_video(projet, plan, prompt)
    fiche = registre(projet, 'videos').get(str(n), {})
    courant = fiche.get('courante', {})
    resultat = fiche.get('versions', {}).get(base, {}).get('resultat')
    relatif = relatif_media('videos', n)
    if (courant == resultat and cle_media('videos', n) not in projet.demandes
            and projet.fichier_intact(relatif, courant.get('sha256'))):
        return relatif
    return None


def produire_videos(projet, portail, numeros=None, *, delai=DELAI_VIDEO, refaire=None):
    plans, prompts = donnees_visuelles(projet, 'videos')
    if not reel(delai) or delai <= 0:
        raise ErreurClip('Le délai de suivi doit être positif.')
    if refaire is not None and numeros is not None:
        raise ErreurClip('Choisissez « --plans » ou « --refaire ».')
    selection = plan_selection(plans, [refaire] if refaire is not None else numeros)

    def terminer():
        fichiers = [video_a_jour(projet, p, prompts[p['n']]) for p in plans]
        if all(fichiers):
            projet.terminer('videos', fichiers)

    return produire_lot(selection, lambda p: produire_video(
        projet, portail, p, prompts[p['n']], refaire=refaire is not None, delai=delai), terminer)


def etat_videos(projet):
    if projet.etapes['plans']['etat'] == 'a_faire':
        raise ErreurClip('Les plans doivent être choisis pour afficher l’état des vidéos.')
    plans = lire_json(projet.chemin(PLANS))['plans']
    parents_faits = projet.etapes['images']['etat'] == 'fait'
    prompts = ({p['n']: p for p in lire_json(projet.chemin(PROMPTS))['plans']} if parents_faits else {})
    for plan in plans:
        n = plan['n']
        demande = projet.demandes.get(cle_media('videos', n))
        if demande:
            etat = f'en attente ({demande["id"] or "sans identifiant"})'
        elif parents_faits and video_a_jour(projet, plan, prompts[n]):
            etat = 'présent'
        else:
            etat = 'absent'
        yield n, etat
