"""Choix du modèle d'images."""
from outils.clip.cli import main
from outils.clip.projet import Projet, regler
from outils.clip.titrage import preparer_titrage


def test_changer_de_modele_perime_style_sans_toucher_au_script(tmp_path, monkeypatch):
    monkeypatch.setenv('VERTIA_CLIPS_DIR', str(tmp_path))
    reglages = regler('Test', 'Mer', 10, 'auto', 0)
    with Projet.ouvrir('essai', reglages=reglages) as projet:
        (projet.dossier / 'a.md').write_text('x', encoding='utf-8')
        projet.terminer('script', ['a.md'])
        projet.terminer('style', ['a.md'])
        assert projet.modele_images is None
    assert main(['modele', 'essai', '--images', 'z_image']) == 0
    with Projet.ouvrir('essai') as projet:
        assert projet.modele_images == 'z_image'
        assert projet.etapes['style']['etat'] == 'perime'
        assert projet.etapes['script']['etat'] == 'fait'
        projet.terminer('style', ['a.md'])
    assert main(['modele', 'essai', '--images', 'qwen']) == 0
    with Projet.ouvrir('essai') as projet:
        assert 'modele_images' not in projet.donnees
        assert projet.etapes['style']['etat'] == 'perime'


def test_creer_avec_z_image_et_credits(tmp_path, monkeypatch):
    monkeypatch.setenv('VERTIA_CLIPS_DIR', str(tmp_path))
    assert main(['creer', 'promo', '--theme', 'Mer', '--modele-images', 'z_image']) == 0
    with Projet.ouvrir('promo') as projet:
        assert projet.modele_images == 'z_image'
        credits = preparer_titrage(projet.reglages, 30, modele_images=projet.modele_images)['credits']
    assert 'Images : Z-Image Turbo (Apache 2.0)' in credits
    assert not any('Qwen' in ligne for ligne in credits)
    assert any('Qwen' in ligne for ligne in preparer_titrage({'titre': 'x'}, 30)['credits'])
