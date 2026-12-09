# JoBestHub : ton assistant de recherche d'emploi 🚀

*[English version](README.md)*

JoBestHub tourne sur ton propre ordinateur : ton CV et tes infos restent chez toi. L'appli marche pour tous les métiers : compta, marketing, ingénierie, santé, RH, vente, juridique, enseignement, etc.

## 1. Installer (une seule fois)

Il te faut **Python 3.10 ou plus récent** ([python.org/downloads](https://www.python.org/downloads/)). Sous Windows, coche « Add Python to PATH » pendant l'installation.

Télécharge l'appli : sur cette page GitHub, clique sur **Code → Download ZIP**, puis décompresse le dossier.

## 2. Lancer

- **Windows :** double-clique sur `start.bat`
- **Mac / Linux :** ouvre un terminal dans le dossier et tape `./start.sh`

La première fois, l'appli te demande un **e-mail et un mot de passe** : ce sera ton compte, garde-les bien. L'installation prend ensuite quelques minutes, puis l'appli s'ouvre toute seule dans ton navigateur.

Mot de passe oublié ? Relance avec `start.bat --reset-password` (Windows) ou `./start.sh --reset-password` (Mac/Linux). Pour l'arrêter, ferme la fenêtre du terminal. Pour la relancer, refais la même chose.

**Avec Docker :** lance `start-docker.bat` (Windows) ou `./start-docker.sh` (Mac/Linux), puis ouvre http://localhost:8080. Pour l'arrêter : `start-docker.bat stop` ou `./start-docker.sh stop`.

## 3. Créer ton profil (5 minutes)

1. **Connecte-toi** (*Sign in*) avec l'e-mail et le mot de passe que tu as choisis au premier lancement : ton compte est déjà créé.
   Avec **Docker**, clique plutôt sur **Create account** (créer un compte) avec ton nom, ton e-mail et un mot de passe.
2. Une fenêtre de configuration s'ouvre. **Dépose ton CV** (PDF ou Word) : ton profil se remplit automatiquement (postes, compétences, langues, expérience).
3. Vérifie les **postes recherchés**, **où tu veux travailler**, **où tu habites** et tes **compétences**. Corrige si besoin.
4. L'e-mail d'envoi est **facultatif**. Sans lui, les candidatures sont préparées en **brouillon** et tu les envoies toi-même. Pour que l'appli les envoie elle-même, voir [Activer l'envoi des e-mails](#5-activer-lenvoi-des-e-mails-facultatif).
5. Clique sur **Save & search jobs now** (enregistrer et chercher maintenant) pour lancer une recherche, et coche **Run automatically** (lancer automatiquement) si tu veux qu'elle tourne toute seule toutes les quelques heures.

La recherche ne démarre que si ton profil est complet. La liste de vérification te dit ce qu'il manque.

## 4. Ensuite

- Les offres trouvées sont notées selon ton profil. Les meilleures sont en haut.
- Rien n'est envoyé sans ton accord : par défaut tout reste en brouillon.
- Tu peux couper l'automatisation à tout moment.
- Les recherches automatiques ne tournent que lorsque l'appli est ouverte sur ton ordinateur.

## 5. Activer l'envoi des e-mails (facultatif)

Par défaut, l'appli prépare les candidatures en brouillon. Pour qu'elle les envoie elle-même par e-mail, il faut 3 choses.

**a) Créer un mot de passe d'application Gmail** (ce n'est pas ton mot de passe habituel)

1. Compte Google → **Sécurité** → vérifie que la **validation en deux étapes** est activée.
2. Cherche **« Mots de passe des applications »** et crée-en un nommé « JoBestHub ».
3. Garde le code de 16 lettres affiché.

**b) Autoriser l'envoi dans le fichier `.env`**

Le fichier `.env` se trouve dans le dossier de l'appli (il est créé au premier lancement ; sous Mac/Linux il est caché, `Cmd+Maj+.` pour l'afficher sur Mac). Ouvre-le avec un éditeur de texte et mets ces deux lignes (modifie-les si elles existent déjà) :

```
AUTO_APPLY_MODE=send
OUTBOUND_SEND_ENABLED=true
```

Avec Docker, crée ce fichier `.env` à côté de `docker-compose.local.yml` avec ces deux lignes.

Ensuite, arrête l'appli et relance-la.

**c) Connecter ton e-mail dans l'appli**

Ouvre la fenêtre de configuration, étape **4. Sending** (envoi) :

- **Sender name / Sender email address :** ton nom et ton adresse Gmail
- **SMTP server :** `smtp.gmail.com`, **Port :** `587`
- **App password :** le code de 16 lettres
- **When a job matches :** choisis **Send the application automatically** (envoyer automatiquement)

Puis clique sur **Save**.

À savoir :

- Seules les offres qui correspondent bien à ton profil sont envoyées, avec ton CV en pièce jointe, et pas plus de 5 par jour par défaut.
- Pour revenir aux brouillons, choisis **Prepare a draft for me to review** à l'étape 4, ou remets `AUTO_APPLY_MODE=draft` dans `.env`.
- Le mot de passe d'application reste dans l'appli, sur ton ordinateur. Tu peux le supprimer à tout moment depuis ton compte Google.

## Un souci ?

Envoie une capture d'écran à la personne qui t'a partagé l'appli 🙂
