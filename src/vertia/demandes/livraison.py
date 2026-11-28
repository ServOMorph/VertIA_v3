from __future__ import annotations

import errno
import json
import logging
import shutil
import stat
from datetime import datetime, timezone
from pathlib import Path


def horodatage():
    return datetime.now(timezone.utc).isoformat()


def _stat_sans_lien(chemin):
    infos = chemin.lstat()
    if (stat.S_ISLNK(infos.st_mode)
            or getattr(infos, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError('Lien ou point de réanalyse dans le chemin de nettoyage.')
    return infos


class Livraison:
    def __init__(self, outbox: Path):
        self.outbox = Path(outbox)

    def journal(self, demande_id, evenement, **details):
        self.outbox.mkdir(parents=True, exist_ok=True)
        with (self.outbox / 'journal.jsonl').open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(dict(id=demande_id, evenement=evenement,
                                        horodatage=horodatage(), **details), ensure_ascii=False) + '\n')

    def livrer(self, demande, numero, fichiers, travail, module, duree):
        if not fichiers:
            raise ValueError('Le moteur n’a produit aucun fichier.')
        sources = [Path(path).resolve() for path in fichiers]
        travail_resolu = travail.resolve()
        if any(not path.is_relative_to(travail_resolu) or not path.is_file() for path in sources):
            raise ValueError('Fichier produit hors du dossier de travail.')
        dossier = self.outbox / demande['session'] / demande['id']
        dossier.mkdir(parents=True, exist_ok=True)
        cibles = []
        for index, source in enumerate(sources, 1):
            suffixe = '' if len(sources) == 1 else f'_{index}'
            # Le fichier JSON est réservé aux métadonnées de l’essai.
            if source.suffix.lower() == '.json' and not suffixe:
                suffixe = '_1'
            cible = (dossier / f'essai_{numero}{suffixe}{source.suffix}').resolve()
            if cible.is_relative_to(travail_resolu) or cible in cibles:
                raise ValueError('Destination de livraison invalide.')
            shutil.copyfile(source, cible)
            cibles.append(cible)
        for source, cible in zip(sources, cibles):
            if not cible.is_file() or cible.stat().st_size != source.stat().st_size:
                raise OSError('Copie livrée absente ou de taille différente du fichier produit.')
        chemins = [str(cible) for cible in cibles]
        metadata = dict(capacite=demande['capacite'], params=demande['params'],
                        module=module.nom, version=module.version, duree=duree,
                        horodatage=horodatage(), modele=demande['params'].get('modele'),
                        seed=demande['params'].get('seed'), chemins=chemins)
        fichier_metadata = (dossier / f'essai_{numero}.json').resolve()
        if fichier_metadata.is_relative_to(travail_resolu) or fichier_metadata in cibles:
            raise ValueError('Destination des métadonnées invalide.')
        fichier_metadata.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding='utf-8')
        return chemins

    def nettoyer(self, travail):
        outbox_verifie = False
        try:
            racine = (self.outbox / '.travail').absolute()
            travail = travail.absolute()
            if travail.parent.parent != racine or '..' in travail.parts:
                raise ValueError('Dossier d’essai hors de la racine de travail.')
            for dossier in (*reversed(travail.parents), travail):
                if not stat.S_ISDIR(_stat_sans_lien(dossier).st_mode):
                    raise ValueError('Le chemin de nettoyage doit désigner un dossier.')
                if dossier == racine.parent:
                    outbox_verifie = True
            dossiers = [travail]
            while dossiers:
                for chemin in dossiers.pop().iterdir():
                    if stat.S_ISDIR(_stat_sans_lien(chemin).st_mode):
                        dossiers.append(chemin)
            shutil.rmtree(travail)
            try:
                travail.parent.rmdir()
            except OSError as exc:
                if exc.errno != errno.ENOTEMPTY:
                    raise
        except Exception as exc:
            logger = logging.getLogger('vertia.demandes')
            logger.warning(
                'Nettoyage du dossier de travail après livraison impossible : %s', travail, exc_info=True)
            if outbox_verifie:
                try:
                    self.journal(travail.parent.name, 'nettoyage_echec', numero=int(travail.name), erreur=str(exc))
                except Exception:
                    logger.warning('Écriture de l’échec de nettoyage dans le journal impossible.', exc_info=True)
