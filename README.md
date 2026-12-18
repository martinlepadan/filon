# Filon

Filon aide à chercher un stage sans s'y noyer. C'est une petite application locale. Une veille automatique trouve des offres et les résume en fiches complètes. Tu les tries comme dans une appli de rencontre, puis tu suis tes candidatures dans un tableau.

**Filon n'envoie jamais rien à ta place.** Il prépare : fiches, brouillons, kits de candidature, préparations d'entretien, questions à poser au recruteur. Toi, tu relis et tu décides.

- **Tout reste sur ton ordinateur.** Les données sont des fichiers texte (CSV, JSON, Markdown) dans `donnees/`, et l'app ne parle qu'à `localhost`.
- **Rien à installer à part Python.** Le serveur n'utilise que la bibliothèque standard de Python, l'interface est en JavaScript sans dépendance. Il n'y a ni base de données, ni compte, ni Docker.
- **L'interface est en français**, et pensée pour les stages en France : gratification, durée, niveau demandé, note éthique.

![Le tableau des candidatures en colonnes, de A « Nouveau » à F « Clos », sous la ligne « Aujourd'hui » des trois prochaines choses à faire](docs/captures/colonnes.png)

*Les captures montrent des données de démonstration : toutes les structures et les offres sont inventées (voir « Essayer avec la démo »). Elles se prennent toujours sur la démo, jamais sur tes vraies données : `docs/` part sur GitHub.*

## Ce que ça fait

| | |
|---|---|
| ![Le tri : une offre à la fois, à écarter, garder ou entourer comme coup de cœur](docs/captures/tri.png) | ![Comparer trois offres côte à côte](docs/captures/comparer.png) |
| **Le tri** : une offre à la fois, avec sa fiche complète. | **Comparer** jusqu'à trois offres, reste après loyer compris. |
| ![La fiche d'une offre à l'étape « Cette semaine » : le kit de candidature et ce que Filon demande de relire](docs/captures/questions.png) | ![Statistiques : la semaine écoulée et les sept prochains jours, puis les fiches, les notes et la rémunération des offres](docs/captures/statistiques.png) |
| **Les questions au recruteur**, les doublons, et le kit relu par Filon. | **Ce qui obtient des réponses**, et ce que demandent les offres, outil par outil. |
| ![Entretiens : la banque de questions et l'entraînement chronométré](docs/captures/entretiens.png) | ![Les entreprises suivies et les offres qu'elles viennent de publier](docs/captures/entreprises.png) |
| **Entretiens** : les questions posées, prévues et classiques, et l'entraînement. | **Les entreprises suivies**, lues sans IA par les API de leurs sites carrière. |

- **Tableau des candidatures.** Les étapes sont Nouveau, Cette semaine, Envoyé, Relancé, En discussion, Clos, rangées comme les halls A à F d'un catalogue : chaque fiche y a son code (A1, B2…). Nouveau garde en haut les offres à trier, puis la Sélection : les offres gardées au tri, les six premières en vue, les autres repliées par structure, avec un bouton pour clore d'un coup celles qui semblent passées (annonce retirée, date limite dépassée, trois semaines sans suite) et un autre pour en comparer deux ou trois. « Cette semaine » tient cinq fiches ; vide, elle propose le haut de la Sélection. Les contacts pas encore écrits et les fiches closes sont rangés à part, comptés. En haut, « Aujourd'hui » montre les trois prochaines choses à faire, un entretien toujours en premier, et une ligne compte les fiches de chaque étape ; un clic y mène. Il existe trois affichages : colonnes, tableau, par entreprise ; les filtres sont rangés dans un menu.
- **Fiches complètes.** Pour chaque offre : missions, profil demandé, outils, rémunération, durée, niveau, points bloquants, note éthique (rien à signaler, à vérifier ou problème). Pas besoin d'ouvrir l'annonce.
- **Le tri.** Les nouvelles offres passent une par une : écarter, garder ou coup de cœur. Les coups de cœur sont entourés au stylo sur le tableau. Après « Écarter », Filon demande pourquoi (sujet, durée, rémunération, éthique…), sans obligation de répondre. Le tri ne s'ouvre jamais tout seul : le bouton « Trier » indique combien d'offres attendent. Filon en tire tes goûts et affiche une affinité pour chaque offre. Il n'écarte rien de lui-même.
- **Les questions au recruteur.** Si une offre dure plus longtemps que ta période, commence trop tôt ou ne dit pas combien elle paie, Filon prépare un message à copier. Il note ensuite la réponse : la durée acceptée lève le point bloquant, le montant donné remplace « inconnue ».
- **Kits et préparations, sur demande.** Le kit de candidature explique pourquoi toi, ce qu'il faut adapter dans le CV et comment répondre aux points bloquants. La préparation d'entretien tient compte de ce qui a coincé lors des entretiens précédents (journal « Après l'entretien »).
- **Relus avant usage.** Filon relit chaque brouillon, kit et préparation, sans IA. Il signale un outil absent de ton CV, un chiffre qu'on ne trouve ni dans ton CV, ni dans ton profil, ni dans l'annonce, et les passages entre crochets à compléter. Une IA invente parfois un résultat : c'est là qu'on le voit.
- **Entretiens.** Une banque de questions réunit celles qu'on t'a vraiment posées, celles que prévoient les préparations, des classiques et les tiennes. Tu t'entraînes une question à la fois, deux minutes chrono, puis tu notes si elle est prête. La préparation suivante reprend celles à retravailler.
- **Ce qui obtient des réponses.** Les statistiques comparent les réponses reçues selon la note de la veille, l'affinité du tri, le type de structure et le site de l'annonce, avec le délai de réponse médian. Tu vois si la note prédit vraiment quelque chose.
- **Comparer** deux ou trois offres côte à côte. Filon indique aussi **le reste après loyer**, si tu as indiqué tes loyers, et repère **les doublons** (la même offre publiée sur deux sites) et **les offres republiées** ou en ligne depuis plus de deux mois, parfois déjà pourvues.
- **Ajouter une offre depuis ton navigateur.** Le favori « + Filon » (dans « Ajouter une offre ») remplit le formulaire depuis la page de l'annonce et garde son texte. Si la fenêtre de Filon est ouverte, le formulaire s'y ouvre et l'onglet se ferme ; sinon Filon s'ouvre dans le navigateur. Recrée le favori pour en profiter : l'ancien ouvre toujours le navigateur. Le texte reste lisible si l'annonce est retirée, et la veille s'en sert pour écrire la fiche.
- **Suivre des entreprises sans IA.** Pour une entreprise qui publie ses offres sur Ashby, Greenhouse, Lever, Workable, SmartRecruiters, Recruitee, Teamtailor, Welcome Kit ou Workday, Filon lit directement leur liste et garde celles qui te correspondent. Ça ne consomme rien de ton accès à Claude.
- **Vérifier que les annonces sont en ligne**, grâce aux API publiques des sites carrière Ashby, Greenhouse, Lever et Workday.
- **Notifications de bureau** pour une offre notée 4 ou 5, une date limite proche, un kit prêt ou une offre repérée chez une entreprise suivie. Le bouton « Ouvrir » mène à la fiche.
- **Ctrl+K** pour aller à une offre ou lancer une commande. `/` cherche, `j` et `k` passent à la fiche suivante, `1` à `6` changent l'étape.

## Installation

Il faut Python 3.10 ou plus récent. Sous Linux :

```bash
git clone https://github.com/martinlepadan/filon.git
cd filon
./install.sh
```

`install.sh` vérifie ce qui est disponible, crée `donnees/` et ajoute Filon au menu des applications. Il ne demande jamais `sudo`. Avec GTK 4, libadwaita et WebKitGTK 6, Filon s'ouvre dans sa propre fenêtre. Sinon, il s'ouvre dans ton navigateur. Le clic droit sur l'icône propose toujours « Ouvrir dans le navigateur ».

| | Fenêtre native | CV en PDF | Notifications |
|---|---|---|---|
| Debian, Ubuntu | `python3-gi gir1.2-adw-1 gir1.2-webkit-6.0` | `poppler-utils` | `libnotify-bin` |
| Fedora | `python3-gobject libadwaita webkitgtk6.0` | `poppler-utils` | `libnotify` |
| Arch | `python-gobject libadwaita webkitgtk-6.0` | `poppler` | `libnotify` |

Ces paquets sont facultatifs : `install.sh` dit lesquels manquent sur ta distribution. Si la fenêtre native ne trouve plus GTK ou WebKit (après une mise à jour, par exemple), Filon le signale et s'ouvre dans le navigateur.

Dans la fenêtre : Ctrl+F cherche dans la page, Ctrl+P imprime, Ctrl+R recharge, Ctrl+W ferme, Ctrl+plus et Ctrl+moins zooment.

Sans l'installateur, ou sous macOS :

```bash
python3 app/server.py        # puis ouvre http://localhost:8787
```

Sous macOS, le tableau, le tri, les fiches et la veille marchent. Il n'y a ni fenêtre native, ni entrée de menu, ni notifications, et le bouton « Ouvrir » d'une pièce jointe échoue (il passe par `xdg-open`) : ces parties sont propres à Linux. Sous Windows, passe par WSL : le serveur y tourne et le navigateur de Windows l'atteint sur `localhost`.

### Désinstaller

```bash
./desinstaller.sh
```

Il retire Filon du menu et efface ce que la fenêtre écrit hors du dossier (`~/.local/share/filon`, `~/.cache/filon` avec le journal du serveur, `~/.config/filon`). Tes données et le code restent : supprime le dossier `filon` toi-même pour tout effacer.

## Premier lancement

![La configuration du premier lancement : ce que tu cherches](docs/captures/configuration.png)

Filon te pose quelques questions : ton CV, ce que tu cherches (type, période, durée, rémunération minimale), où, et ce qui t'intéresse ou ce que tu veux éviter. Tes réponses vont dans `donnees/reglages.json`, et un profil de recherche lisible est écrit dans `donnees/profil.md`. L'app s'en sert pour lire les offres, et la veille pour chercher. Tout se modifie plus tard, dans Profil, avec « Refaire la configuration ».

## Essayer avec la démo

Pour voir Filon rempli sans rien configurer, avec une douzaine d'offres inventées :

```bash
FILON_DATA=/tmp/filon-demo python3 app/demo.py
FILON_DATA=/tmp/filon-demo VEILLE_PORT=8788 python3 app/server.py   # puis ouvre http://localhost:8788
```

La démo n'écrit que dans un dossier vide : elle ne touche jamais à tes données.

## La veille

La veille trouve les offres, écrit les fiches et prépare les brouillons et les kits. Ce sont des tâches planifiées de [Claude Code](https://claude.com/claude-code) qui suivent `veille/veille-complete.md` et `veille/veille-express.md`. La marche à suivre est dans [`veille/LISEZMOI.md`](veille/LISEZMOI.md). La veille utilise ton propre accès à Claude.

La veille n'écrit jamais `offres.csv` elle-même : elle passe par `python3 app/ajouter_offres.py <offres.json>`, qui écarte les offres déjà présentes et attend que l'app ait fini d'écrire (les deux partagent un verrou). Pour une page carrière qui ne s'affiche qu'en JavaScript, `python3 app/entreprises.py --detecter <adresse>` retrouve le site d'offres qu'elle utilise.

Les autorisations de la veille sont dans `.claude/settings.json` : ses propres scripts, la recherche web, et l'écriture dans `donnees/` seulement. Un garde-fou (`.claude/hooks/garde-fichiers.py`) refuse toute commande qui touche aux pièces, aux sauvegardes, ou aux dossiers que tu listes dans `.claude/dossiers-proteges.txt`. Les commandes shell tournent aussi dans le bac à sable de Claude Code, sans réseau ni accès aux pièces : voir [`veille/LISEZMOI.md`](veille/LISEZMOI.md) pour ce qu'il demande sur Ubuntu.

Sans veille, Filon reste utile comme tableau de suivi : le bouton « Ajouter une offre » sert à les saisir à la main.

## Tes données

- Elles sont toutes dans `donnees/`, ou dans le dossier indiqué par la variable d'environnement `FILON_DATA`. Le `.gitignore` est une liste blanche : seul le code peut partir dans un commit.
- Filon fait une copie de tes données chaque jour, avant la première modification, dans `donnees/sauvegardes/`. Il garde les 14 derniers jours et une copie par mois sur 6 mois. Pour les voir ou les restaurer :

  ```bash
  python3 app/sauvegarde.py
  python3 app/sauvegarde.py --restaurer 2026-12-12
  ```

  La restauration copie d'abord l'état actuel : on peut toujours revenir en arrière. Elle remplace les fichiers un par un et garde ceux que la copie n'a pas (ton CV compris) ; `--strict` les retire aussi.
- Si un fichier est abîmé (édité à la main, passé par un tableur), Filon ne l'écrase pas : il le dit dans un bandeau, met une copie `<fichier>.illisible-<date>` à côté et refuse de l'écrire tant qu'il n'est pas réparé. Une fois réparé, tu peux supprimer la copie.
- Le serveur n'écoute que sur `127.0.0.1` et refuse les requêtes venues d'un autre site.

## Tests

```bash
python3 -m unittest discover -s tests -t . -b   # le serveur, les données, les outils
node --test tests/js/*.test.mjs                 # le JavaScript de l'interface, sans navigateur (Node 18 ou plus)
```

Les tests travaillent dans un dossier temporaire et ne touchent jamais `donnees/`. Les tests JavaScript n'ont aucune dépendance : ils chargent `app/static/` dans Node et vérifient les fonctions sans DOM (dates, tri, filtres, échappement, lecture des annonces).

La fenêtre native a son propre test de bout en bout. Il l'ouvre sur tes données, vérifie que l'app démarre, que les liens partent dans le navigateur et qu'une note tapée juste avant de fermer ou de recharger est enregistrée, puis la referme. Lance-le de préférence sur la démo :

```bash
FILON_DATA=/tmp/filon-demo VEILLE_PORT=8788 python3 app/fenetre.py --selftest
```

L'intégration continue (`.github/workflows/tests.yml`) lance à chaque push les tests Python de 3.10 à 3.13, les tests JavaScript, `shellcheck` et une recherche de données personnelles, plus ce test de la fenêtre sur un écran virtuel, à titre indicatif.

## Projets voisins

D'autres outils font une partie de ce travail :

- [career-ops](https://github.com/career-ops-hq/career-ops), très proche dans l'esprit : agent Claude Code, notation des offres, kits, rien n'est envoyé. Il se manie en ligne de commande et en Markdown.
- [JobSync](https://github.com/Gsync/jobsync) et [job-ops](https://github.com/DaKheera47/job-ops) sont des suivis auto-hébergés plus lourds : base de données, Docker.
- Des services en ligne comme Huntr ou Teal.

Ce qui distingue Filon : le tri apprend de tes raisons de refus au lieu de postuler à ta place, les fiches sont pensées pour les stages en France, et tout tourne en local avec Python seul.

## Licence

Le code est sous licence MIT. La police Archivo (`app/static/fonts/`) est sous licence SIL Open Font License 1.1.
