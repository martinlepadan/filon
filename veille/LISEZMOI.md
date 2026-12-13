# La veille

La veille est la partie de Filon qui cherche les offres. Ce n'est pas un programme : c'est une consigne écrite pour Claude Code, que Claude suit pas à pas. Il y en a deux :

- `veille-complete.md` : la recherche complète. Claude ouvre les pages carrière de `donnees/sources.md` et lance des recherches sur le web. Il note chaque offre de 1 à 5 avec une note éthique (✅ ⚠ ⛔), écrit une fiche par offre, et propose de temps en temps quelques contacts (pages professionnelles publiques). Il rédige aussi des brouillons de mail pour les meilleures offres, les kits et préparations d'entretien demandés depuis l'app, puis un résumé dans `donnees/digests/`.
- `veille-express.md` : un passage rapide sur les pages carrière prioritaires (la section « Vérification express » de `sources.md`), pour les jours sans veille complète.

Tout ce que la personne cherche vient de ses données : `donnees/reglages.json` (la configuration faite au premier lancement de Filon), `donnees/profil.md` (le profil en texte libre, modifiable dans l'app) et `donnees/cv/cv.txt` (le texte du CV, s'il a été donné). À son premier passage, la veille complète crée `donnees/sources.md` si le fichier n'existe pas : relis-le et corrige-le ensuite.

Deux scripts de l'app travaillent sans IA et la veille s'en sert : `app/entreprises.py` lit les offres des entreprises suivies par les API publiques de leurs sites carrière, et `app/controle.py` relit les brouillons, kits et préparations pour signaler un outil ou un chiffre qui ne vient ni du CV ni du profil.

## Ce qu'il faut

- Claude Code (l'application de bureau, ou Claude Code en ligne de commande pour un lancement à la main).
- Le dossier Filon ouvert comme projet dans Claude Code.
- Filon configuré : lance l'app une fois et réponds aux questions du premier écran.

## Lancer la veille une fois, à la main

Ouvre Claude Code dans le dossier Filon et demande :

> Lance la veille complète en suivant veille/veille-complete.md

ou, pour la version rapide :

> Lance la veille express en suivant veille/veille-express.md

Au premier passage, Claude Code te demande sans doute l'autorisation de lire des pages web et de lancer les scripts `python3 app/...`. Accorde ce dont la veille a besoin : une tâche planifiée qui attend une autorisation ne peut pas avancer seule.

## La planifier

Dans l'application de bureau Claude Code, demande à Claude de créer une tâche planifiée, par exemple :

> Crée une tâche planifiée qui suit veille/veille-complete.md dans ce dossier, le lundi et le jeudi à 9 h, et une autre qui suit veille/veille-express.md les mardis, mercredis et vendredis à 9 h.

Une tâche planifiée tourne sur ton ordinateur : s'il est éteint ou en veille à l'heure prévue, le passage peut être manqué. L'app Filon montre quand la veille est passée et ce qui a échoué (écran Veille, d'après `donnees/journal_veille.json`).

Pour que l'app affiche tes horaires (« lun. et jeu. 9 h »), va dans Profil → Refaire la configuration → Réglages avancés. Ce champ sert seulement à l'affichage : il ne planifie rien.

## Ce que ça coûte

La veille utilise ton abonnement ou ton crédit Claude, comme n'importe quelle conversation. La veille complète est longue (beaucoup de pages lues, parfois plusieurs agents en parallèle) et compte nettement plus que la veille express. Si tu atteins tes limites, espace les passages ou réduis le nombre de pages carrière dans `sources.md`.

## Ce qu'elle ne fait jamais

- Elle n'envoie rien : aucun mail, aucune candidature, aucun formulaire, aucun compte créé. Les brouillons et les kits restent dans `donnees/`. C'est toi qui relis et qui décides.
- Elle ne lit que des pages publiques, ne met jamais ton nom ni ton email dans une recherche, et ne donne jamais l'email d'un contact.
- Elle n'invente ni offre, ni personne, ni expérience : ce qu'elle ne sait pas est écrit entre crochets.
- Elle ne lit aucun fichier hors du dossier Filon et de son dossier de données.

Ces règles sont écrites dans les consignes elles-mêmes. Claude les suit, mais relis ce qu'il produit avant de t'en servir.
