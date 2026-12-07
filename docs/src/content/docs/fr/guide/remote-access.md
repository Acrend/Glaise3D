---
title: Accès à distance
description: Comment ouvrir Glaise3D à un téléphone ou à un autre ordinateur du même réseau, avec un seul jeton, et pourquoi la connexion ne doit pas quitter un réseau de confiance telle quelle.
sidebar:
  order: 4
---

Par défaut, Glaise3D n'écoute que sur votre propre machine : `compose.yaml` publie le port sur
`127.0.0.1`. Pour utiliser l'atelier depuis un téléphone, ou pour mettre le GPU dans une autre
pièce, vous l'ouvrez au réseau volontairement, avec un jeton.

Les raisons de chaque règle ci-dessous sont dans
l'[ADR 0027](../../decisions/0027-one-token-opens-the-application-to-another-machine.md) (en
anglais).

## Pourquoi un jeton

Glaise3D n'a pas de comptes. Quiconque atteint l'application peut lancer des travaux, télécharger
des modèles et supprimer la bibliothèque : l'ouvrir ne doit jamais arriver par accident.

## Les deux réglages

Mettez-les dans le fichier `.env` à côté de `compose.yaml` (voyez [Installation](installing.md)).

| Réglage | Défaut | Ce qu'il fait |
| --- | --- | --- |
| `GLAISE_BIND` | `127.0.0.1` | L'adresse sur laquelle l'application est publiée. Toute adresse qui n'est pas une adresse de bouclage la rend joignable depuis le réseau |
| `GLAISE_ACCESS_TOKEN` | aucun | Le jeton qui ouvre l'application : seize caractères au moins. Sans lui, la porte est ouverte |

Fabriquez un jeton avec :

```sh
openssl rand -hex 24
```

## Ce que fait la porte

- **Un seul jeton.** Le plan de contrôle est lui-même la porte ; il n'y a pas de second
  conteneur. Le jeton est demandé une fois, par un écran de l'interface.
- **Une session par navigateur.** Le jeton est vérifié une fois, puis le navigateur garde un
  cookie qui contient un identifiant de session aléatoire (`HttpOnly`, `SameSite=Strict`). Le
  jeton lui-même n'est jamais conservé dans le navigateur. Les sessions vivent dans la mémoire du
  plan de contrôle : soixante-quatre au plus, chacune prend fin au bout de trente jours ou quand
  le plan de contrôle redémarre, auquel cas vous saisissez à nouveau le jeton. Quand une session
  prend fin (vous quittez, elle expire, ou une soixante-cinquième la pousse dehors), les mises à
  jour en direct que recevaient ses onglets s'arrêtent aussitôt.
- **Une limite aux mauvais essais.** Cinq mauvais jetons depuis une même adresse, ou trente
  depuis toutes les adresses ensemble, en dix minutes : les suivants ne sont même pas comparés, et
  la réponse dit combien de temps attendre. Un navigateur déjà entré continue de fonctionner.
- **Aucun autre site ne peut afficher le studio dans un cadre**, porte ouverte ou fermée : aucune
  page ne peut le cacher sous ses propres boutons pour vous y faire cliquer. Les pages de
  l'interface ne chargent par ailleurs de scripts que depuis le plan de contrôle (une
  `Content-Security-Policy`). Ouvrez le studio dans son propre onglet plutôt que dans un tableau de
  bord.
- **Pas de démarrage sans jeton quand l'application est joignable.** Si `GLAISE_BIND` n'est pas
  une adresse de bouclage et qu'aucun jeton n'est défini, le plan de contrôle refuse de démarrer
  et dit pourquoi. Un jeton de moins de seize caractères est refusé aussi.
- **Les écritures envoyées par un autre site sont refusées**, porte ouverte ou fermée : une
  requête qui n'est pas une simple lecture et dont l'origine nomme un autre hôte que celui auquel
  elle a été envoyée est refusée.
- **Sans jeton, seuls les noms de cette machine sont servis.** Sinon, une page d'un autre site
  pourrait faire pointer son propre nom vers 127.0.0.1 (DNS rebinding) et utiliser l'API depuis
  votre navigateur. Tant que la porte est ouverte, l'API ne répond donc qu'aux requêtes envoyées à
  `localhost`, `127.0.0.1` ou `[::1]`, sur n'importe quel port, et refuse les autres, lectures
  comprises. Pour ouvrir l'application sous un autre nom de cette machine (un nom de
  `/etc/hosts`, par exemple), ajoutez-le à `GLAISE_ALLOWED_HOSTS`, séparé des autres par des
  virgules. `compose.yaml` ajoute `glaise`, le nom du service sur le réseau de la pile, dont les
  tests se servent. Avec un jeton, cette vérification n'est pas nécessaire : le navigateur
  n'envoie la session qu'au nom pour lequel il l'a reçue. Un proxy inverse devant une
  application sans jeton doit garder le `Host` du navigateur, ou vérifier les noms lui-même (voir
  l'[ADR 0041](../../decisions/0041-without-a-token-only-the-names-of-this-machine-are-served.md)).

Un programme qui utilise l'API passe par les mêmes routes et garde le cookie.

## La connexion n'est pas chiffrée

Le jeton et la session circulent en clair sur HTTP. C'est acceptable sur un réseau domestique
auquel vous faites confiance, et nulle part ailleurs.

Pour atteindre l'application depuis l'extérieur d'un tel réseau, placez devant elle quelque chose
qui chiffre : un VPN comme WireGuard ou Tailscale, ou un proxy inverse avec TLS. Derrière un
proxy qui masque les adresses, tous les clients comptent pour une seule adresse : cinq mauvais
jetons font attendre jusqu'à dix minutes tous ceux qui ne sont pas encore entrés.
