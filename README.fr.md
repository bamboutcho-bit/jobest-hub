# JoBestHub : ton assistant de recherche d'emploi 🚀

*[English version](README.md)*

JoBestHub tourne sur ton propre ordinateur : ton CV et tes infos restent chez toi. L'appli marche pour tous les métiers : compta, marketing, ingénierie, santé, RH, vente, juridique, enseignement, etc.

Tu n'as rien à configurer à la main : tout se règle dans l'appli.

## 1. Installer (une seule fois)

Il te faut **Python 3.10 ou plus récent** ([python.org/downloads](https://www.python.org/downloads/)). Sous Windows, coche « Add Python to PATH » pendant l'installation.

Télécharge l'appli : sur cette page GitHub, clique sur **Code → Download ZIP**, puis décompresse le dossier.

## 2. Lancer

- **Windows :** double-clique sur `start.bat`
- **Mac / Linux :** ouvre un terminal dans le dossier et tape `./start.sh`

La première fois, l'appli te demande un **e-mail et un mot de passe** : ce sera ton compte, garde-les bien. L'installation prend ensuite quelques minutes (elle télécharge aussi un navigateur pour remplir les formulaires de candidature), puis l'appli s'ouvre toute seule dans ton navigateur.

- Pour l'arrêter : ferme la fenêtre du terminal. Pour la relancer : refais la même chose.
- Mot de passe oublié ? Relance avec `start.bat --reset-password` (Windows) ou `./start.sh --reset-password` (Mac/Linux).

**Avec Docker :** lance `start-docker.bat` (Windows) ou `./start-docker.sh` (Mac/Linux), puis ouvre http://localhost:8080. Pour l'arrêter : `start-docker.bat stop` ou `./start-docker.sh stop`.

## 3. Créer ton profil (5 minutes)

1. **Connecte-toi** (*Sign in*) avec l'e-mail et le mot de passe choisis au premier lancement : ton compte est déjà créé.
   Avec **Docker**, clique plutôt sur **Create account** (créer un compte).
2. Une fenêtre de configuration s'ouvre. **Dépose ton CV** (PDF ou Word) : ton profil se remplit automatiquement (postes, compétences, langues, expérience).
3. Vérifie les **postes recherchés**, **où tu veux travailler**, **où tu habites** et tes **compétences**. Corrige si besoin.
4. L'étape **Sending** (envoi) est **facultative** : sans e-mail, les candidatures sont préparées en **brouillon** et tu les envoies toi-même. Voir [Envoyer les candidatures automatiquement](#5-envoyer-les-candidatures-automatiquement-facultatif).
5. Clique sur **Save & search jobs now** (enregistrer et chercher maintenant), et coche **Run automatically** (lancer automatiquement) pour qu'une recherche tourne toute seule toutes les quelques heures.

La recherche ne démarre que si ton profil est complet. La liste de vérification te dit ce qu'il manque.

## 4. Ensuite

- Les offres trouvées sont notées selon ton profil. Les meilleures sont en haut.
- Rien n'est envoyé sans ton accord : par défaut tout reste en brouillon.
- Tu peux couper l'automatisation à tout moment.
- Les recherches automatiques ne tournent que lorsque l'appli est ouverte sur ton ordinateur.

## 5. Envoyer les candidatures automatiquement (facultatif)

**a) Crée un mot de passe d'application Gmail** (ce n'est pas ton mot de passe habituel)

1. Compte Google → **Sécurité** → vérifie que la **validation en deux étapes** est activée.
2. Cherche **« Mots de passe des applications »** et crée-en un nommé « JoBestHub ».
3. Garde le code de 16 lettres affiché.

**b) Dans l'appli**, fenêtre de configuration, étape **4. Sending** :

- **Sender name / Sender email address :** ton nom et ton adresse Gmail
- **SMTP server :** `smtp.gmail.com`, **Port :** `587`
- **App password :** le code de 16 lettres
- **When a job matches :** choisis **Send the application automatically** (envoyer automatiquement)

Puis clique sur **Save**. C'est tout.

À savoir :

- Seules les offres qui correspondent bien à ton profil sont envoyées, avec ton CV en pièce jointe, et pas plus de 5 par jour par défaut.
- Pour revenir aux brouillons, choisis **Prepare a draft for me to review** à l'étape 4.
- Le mot de passe d'application reste dans l'appli, sur ton ordinateur. Tu peux le supprimer à tout moment depuis ton compte Google.

## 6. Postuler sur les sites (facultatif)

Quand une offre n'a pas d'adresse e-mail, l'appli peut aussi remplir le formulaire de candidature à ta place. **Tout est désactivé par défaut**, et ça ne marche que si tu as choisi **Send the application automatically** (section 5).

- **Sites des entreprises** (Greenhouse, Lever, Workday…) : étape **4. Sending**, coche **Also fill in application forms on company websites**.
- **LinkedIn Easy Apply** et **Indeed** : dans **⚙️ User Settings**, connecte ton compte (le guide « How to get » explique où trouver le cookie) et coche la case **Apply automatically…**.

⚠️ LinkedIn et Indeed interdisent les candidatures automatiques et peuvent restreindre les comptes qui le font. Si tu préfères ne pas prendre de risque, laisse ces cases décochées et utilise le bouton **💼 1-Click Apply** sur chaque offre : il l'ouvre, copie ton message de candidature et l'enregistre.

Si un formulaire pose une question que l'appli ne sait pas remplir, ou affiche un contrôle « je ne suis pas un robot », l'offre est mise de côté pour que tu la termines toi-même.

## Un souci ?

Envoie une capture d'écran à la personne qui t'a partagé l'appli 🙂
