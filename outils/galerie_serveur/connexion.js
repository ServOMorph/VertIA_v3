function connecterDepuisFragment() {
    const parametres = new URLSearchParams(window.location.hash.slice(1));
    if (!parametres.has('cle')) return;

    const adresse = new URL(window.location.href);
    adresse.hash = '';
    window.history.replaceState(window.history.state, '', adresse);
    const cle = parametres.get('cle');
    if (!cle) return;

    const champ = document.getElementById('cle');
    champ.value = cle;
    champ.form.requestSubmit();
}

window.addEventListener('hashchange', connecterDepuisFragment);
connecterDepuisFragment();
