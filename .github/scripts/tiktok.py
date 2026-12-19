# Robot TikTok ArConciergerie : connexion du compte, contrôle et publication (Content Posting API)
# Les jetons TikTok sont conservés chiffrés (clé = secret TIKTOK_CLIENT_SECRET) dans .github/social/tiktok.enc
import json, os, sys, time, secrets, subprocess, urllib.request, urllib.parse, urllib.error
from datetime import datetime
from zoneinfo import ZoneInfo
KEY, SECRET = os.environ.get('TIKTOK_CLIENT_KEY', '').strip(), os.environ.get('TIKTOK_CLIENT_SECRET', '').strip()
os.environ['TIKTOK_CLIENT_SECRET'] = SECRET  # sans espace parasite copié par erreur
MODE = os.environ.get('MODE', 'publier')
BASE = 'https://alexisriccobene.github.io/arconciergerie-social/'
REDIRECT = BASE + 'tiktok.html'
ENC, ETAT, PLAN, DONE = '.github/social/tiktok.enc', '.github/social/tiktok_etat.json', '.github/social/plan.json', '.github/social/publie_tiktok.json'
API = 'https://open.tiktokapis.com/v2'

def req(url, data=None, token=None, js=False):
    h = {}
    if token: h['Authorization'] = 'Bearer ' + token
    if js: h['Content-Type'] = 'application/json; charset=UTF-8'; body = json.dumps(data).encode()
    elif data is not None: h['Content-Type'] = 'application/x-www-form-urlencoded'; body = urllib.parse.urlencode(data).encode()
    else: body = None
    r = urllib.request.Request(url, data=body, headers=h, method='POST' if body is not None else 'GET')
    try:
        with urllib.request.urlopen(r, timeout=120) as x: return json.loads(x.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError('TikTok %s %s : %s' % (e.code, url.split('?')[0].replace(API, ''), e.read()[:500].decode(errors='replace')))

def sauver(tok):
    p = subprocess.run(['openssl', 'enc', '-aes-256-cbc', '-pbkdf2', '-salt', '-a', '-A', '-pass', 'env:TIKTOK_CLIENT_SECRET', '-out', ENC],
                       input=json.dumps(tok).encode(), check=True)
def charger():
    p = subprocess.run(['openssl', 'enc', '-d', '-aes-256-cbc', '-pbkdf2', '-a', '-A', '-pass', 'env:TIKTOK_CLIENT_SECRET', '-in', ENC], capture_output=True, check=True)
    return json.loads(p.stdout)

def jetons(r):
    if 'access_token' not in r: raise RuntimeError('TikTok n a pas délivré de jeton : ' + json.dumps(r)[:400])
    t = time.time()
    return {'access_token': r['access_token'], 'refresh_token': r['refresh_token'], 'open_id': r.get('open_id'), 'scope': r.get('scope'),
            'access_expire': t + r.get('expires_in', 0) - 300, 'refresh_expire': t + r.get('refresh_expires_in', 0)}

def acces():
    tok = charger()
    if time.time() > tok['access_expire']:
        tok = jetons(req(API + '/oauth/token/', {'client_key': KEY, 'client_secret': SECRET, 'grant_type': 'refresh_token', 'refresh_token': tok['refresh_token']}))
        sauver(tok)
    return tok

def etat(extra):
    e = json.load(open(ETAT, encoding='utf-8')) if os.path.exists(ETAT) else {}
    e.update(extra); e['controle'] = datetime.now(ZoneInfo('Europe/Paris')).isoformat(timespec='minutes')
    json.dump(e, open(ETAT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

def createur(tok):
    return req(API + '/post/publish/creator_info/query/', {}, tok['access_token'], js=True).get('data', {})

# ---------- Zernio (application validée par TikTok : publication publique directe) ----------
ZK = os.environ.get('ZERNIO_API_KEY', '').strip()
ZAPI = 'https://zernio.com/api/v1'
VIDEOS = 'https://raw.githubusercontent.com/alexisriccobene/arconciergerie-social/main/.github/social/videos/'
def zreq(meth, path, data=None):
    r = urllib.request.Request(ZAPI + path, data=json.dumps(data).encode() if data is not None else None, method=meth,
                               headers={'Authorization': 'Bearer ' + ZK, 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(r, timeout=180) as x: return x.status, json.loads(x.read() or b'{}')
    except urllib.error.HTTPError as e:
        raise RuntimeError('Zernio %s %s : %s' % (e.code, path, e.read()[:600].decode(errors='replace')))
def z_compte():
    _, r = zreq('GET', '/accounts')
    lst = r.get('accounts', r if isinstance(r, list) else r.get('data', []))
    tt = [a for a in lst if str(a.get('platform', '')).lower() == 'tiktok']
    for a in tt:
        n = ' '.join(str(a.get(k, '')) for k in ('username', 'displayName', 'name', 'handle')).lower()
        if 'arconciergerie' in n: return a['_id'], n
    raise RuntimeError('Compte TikTok ArConciergerie introuvable dans Zernio : ' + json.dumps([{k: a.get(k) for k in ('platform', 'username', 'displayName')} for a in lst])[:400])
def texte_tt(t):
    import re
    corps = re.sub(r'(\s*#\w+)+\s*$', '', t.strip()); tags = re.findall(r'#\w+', t)
    if 'arconciergerie.com' not in corps: corps += '\n\nRéservations et demandes : arconciergerie.com'
    if 'contact@arconciergerie.com' not in corps: corps += '\ncontact@arconciergerie.com'
    vus = []
    for x in tags + ['#Corse', '#VillaDeLuxe', '#CorseDuSud']:
        if x.lower() not in [v.lower() for v in vus]: vus.append(x)
    return corps + '\n\n' + ' '.join(vus[:5])
def z_post(p, acc, test=False):
    reel = p.get('type') == 'reel'
    media = [{'url': VIDEOS + p['video'], 'type': 'video'}] if reel else [{'url': BASE + 'm/' + f, 'type': 'image'} for f in p['images_tiktok']]
    ts = {'privacyLevel': 'PUBLIC_TO_EVERYONE', 'allowComment': True, 'allowDuet': True, 'allowStitch': True,
          'contentPreviewConfirmed': True, 'expressConsentGiven': True, 'draft': False}
    if not reel: ts['autoAddMusic'] = True
    if reel: ts['videoCoverTimestampMs'] = p.get('vignette_ms', 1000)
    psd = {'tiktokSettings': ts}
    if not reel: psd['title'] = p.get('titre_tiktok', '')[:90]
    body = {'content': texte_tt(p['texte_tiktok']), 'mediaItems': media, 'platforms': [{'platform': 'tiktok', 'accountId': acc, 'platformSpecificData': psd}],
            'tiktokSettings': ts, 'publishNow': True}
    if test: body['dryRun'] = True
    st, r = zreq('POST', '/posts', body)
    post = r.get('post', {}) if isinstance(r, dict) else {}
    if st == 207 or post.get('status') in ('failed', 'partial'):
        raise RuntimeError('Zernio : publication refusée ' + json.dumps(r.get('platformResults') or r.get('error') or r)[:500])
    return {'zernio': post.get('_id', 'test'), 'statut': post.get('status', 'ok'), 'mode': 'public (Zernio)', 'avertissements': r.get('warnings', [])}
if ZK and MODE in ('publier', 'verifier'):
    acc, nom = z_compte()
    if MODE == 'verifier':
        etat({'zernio': 'OK', 'zernio_compte': nom})
        for pid in [x for x in os.environ.get('TIKTOK_TEST', '').split(',') if x]:
            p = next(x for x in json.load(open(PLAN, encoding='utf-8')) if x['id'] == pid)
            try: etat({'test zernio ' + pid: z_post(p, acc, test=True)})
            except Exception as e: etat({'test zernio ' + pid: 'échec : ' + str(e)[:500]})
        sys.exit(0)
    plan = json.load(open(PLAN, encoding='utf-8')); done = json.load(open(DONE, encoding='utf-8')) if os.path.exists(DONE) else {}
    now = datetime.now(ZoneInfo('Europe/Paris')); changed = False; errors = []
    for p in plan:
        if 'tiktok' not in p.get('reseaux', []): continue
        when = datetime.fromisoformat(p['date']).replace(tzinfo=ZoneInfo('Europe/Paris'))
        if when > now or (now - when).total_seconds() > 20 * 3600 or not (8 * 60 <= now.hour * 60 + now.minute <= 19 * 60 + 15): continue  # jamais après 19 h
        d = done.setdefault(p['id'], {})
        if d.get('tiktok') or d.get('tiktok_echecs', 0) >= 2: continue
        try: d['tiktok'] = z_post(p, acc); changed = True; print('::notice::%s publié sur TikTok (public)' % p['id'])
        except Exception as e: d['tiktok_echecs'] = d.get('tiktok_echecs', 0) + 1; changed = True; errors.append('%s : %s' % (p['id'], e)); print('::error::' + str(e)[:600])
    if changed: json.dump(done, open(DONE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    if errors: print('\n'.join(errors)); sys.exit(1)
    sys.exit(0)

if not KEY or not SECRET:
    print('::warning::TikTok non configuré (secrets TIKTOK_CLIENT_KEY et TIKTOK_CLIENT_SECRET manquants)'); sys.exit(0)

if MODE == 'page':
    # Page de connexion : le lien d'autorisation contient la clé publique de l'application (client key), jamais le secret
    url = 'https://www.tiktok.com/v2/auth/authorize/?' + urllib.parse.urlencode({'client_key': KEY, 'scope': 'user.info.basic,video.upload,video.publish',
          'response_type': 'code', 'redirect_uri': REDIRECT, 'state': secrets.token_hex(8)})
    tpl = open('docs/connexion.tpl.html', encoding='utf-8').read().replace('{{URL}}', url)
    open('docs/connexion.html', 'w', encoding='utf-8').write(tpl); print('page de connexion générée'); sys.exit(0)

if MODE == 'jeton':
    code = os.environ.get('TIKTOK_CODE', '').strip()
    if not code: print('::error::secret TIKTOK_CODE vide'); sys.exit(1)
    try:
        tok = jetons(req(API + '/oauth/token/', {'client_key': KEY, 'client_secret': SECRET, 'code': urllib.parse.unquote(code),
                                                 'grant_type': 'authorization_code', 'redirect_uri': REDIRECT}))
        sauver(tok)
        u = req(API + '/user/info/?fields=open_id,display_name', token=tok['access_token']).get('data', {}).get('user', {})
        c = createur(tok)
        etat({'connexion': 'OK', 'compte': c.get('creator_username'), 'nom': u.get('display_name') or c.get('creator_nickname'), 'scopes': tok.get('scope'),
              'confidentialite_possible': c.get('privacy_level_options'), 'duree_video_max_s': c.get('max_video_post_duration_sec'),
              'reconnexion_avant': datetime.fromtimestamp(tok['refresh_expire'], ZoneInfo('Europe/Paris')).strftime('%d/%m/%Y')})
        print('::notice::TikTok connecté : @%s' % c.get('creator_username'))
    except Exception as e:
        etat({'connexion': 'échec : ' + str(e)[:400]}); print('::error::' + str(e)[:600]); sys.exit(1)
    sys.exit(0)

if not os.path.exists(ENC): print('TikTok pas encore connecté'); sys.exit(0)
tok = acces()

def publier_video(p):
    c = createur(tok)
    priv = 'PUBLIC_TO_EVERYONE' if os.path.exists('.github/social/tiktok_public') and 'PUBLIC_TO_EVERYONE' in c.get('privacy_level_options', []) else 'SELF_ONLY'  # privé tant que l'application n'est pas validée par TikTok
    info = {'title': p['texte_tiktok'][:2200], 'privacy_level': priv, 'disable_comment': False, 'disable_duet': False, 'disable_stitch': False,
            'video_cover_timestamp_ms': p.get('vignette_ms', 1000), 'brand_content_toggle': False, 'brand_organic_toggle': True}
    # Envoi direct du fichier (FILE_UPLOAD) : pas de dépendance au site, un seul bloc jusqu'à 64 Mo
    f = '.github/social/videos/' + p['video']; n = os.path.getsize(f)
    src = {'source': 'FILE_UPLOAD', 'video_size': n, 'chunk_size': n, 'total_chunk_count': 1}
    mode = 'publication directe'
    try:
        r = req(API + '/post/publish/video/init/', {'post_info': info, 'source_info': src}, tok['access_token'], js=True)
    except RuntimeError as e:
        if 'unaudited_client' not in str(e): raise
        # Application pas encore validée par TikTok : la vidéo part dans la boîte de réception TikTok (brouillon à publier d'un geste)
        r = req(API + '/post/publish/inbox/video/init/', {'source_info': src}, tok['access_token'], js=True); mode = 'brouillon dans TikTok'
    pid = r['data']['publish_id']
    up = urllib.request.Request(r['data']['upload_url'], data=open(f, 'rb').read(), method='PUT',
                                headers={'Content-Type': 'video/mp4', 'Content-Length': str(n), 'Content-Range': 'bytes 0-%d/%d' % (n - 1, n)})
    try: urllib.request.urlopen(up, timeout=300).read()
    except urllib.error.HTTPError as e: raise RuntimeError('TikTok envoi vidéo %s : %s' % (e.code, e.read()[:300]))
    for _ in range(60):
        s = req(API + '/post/publish/status/fetch/', {'publish_id': pid}, tok['access_token'], js=True).get('data', {})
        if s.get('status') in ('PUBLISH_COMPLETE', 'SEND_TO_USER_INBOX'): return {'id': pid, 'mode': mode, 'statut': s.get('status')}
        if s.get('status') == 'FAILED': raise RuntimeError('TikTok a refusé la vidéo : ' + str(s.get('fail_reason')))
        time.sleep(10)
    return {'id': pid, 'mode': mode, 'statut': 'en cours'}

def publier_photos(p):
    c = createur(tok)
    priv = 'PUBLIC_TO_EVERYONE' if os.path.exists('.github/social/tiktok_public') and 'PUBLIC_TO_EVERYONE' in c.get('privacy_level_options', []) else 'SELF_ONLY'  # privé tant que l'application n'est pas validée par TikTok
    info = {'title': p.get('titre_tiktok', '')[:90], 'description': p['texte_tiktok'][:4000], 'privacy_level': priv, 'disable_comment': False, 'auto_add_music': True,
            'brand_content_toggle': False, 'brand_organic_toggle': True}
    src = {'source': 'PULL_FROM_URL', 'photo_cover_index': 0, 'photo_images': [BASE + 'm/' + f for f in p['images_tiktok']]}
    mode = 'publication directe'
    try:
        r = req(API + '/post/publish/content/init/', {'post_info': info, 'source_info': src, 'post_mode': 'DIRECT_POST', 'media_type': 'PHOTO'}, tok['access_token'], js=True)
    except RuntimeError as e:
        if 'unaudited_client' not in str(e): raise
        info = {k: v for k, v in info.items() if k in ('title', 'description')}
        r = req(API + '/post/publish/content/init/', {'post_info': info, 'source_info': src, 'post_mode': 'MEDIA_UPLOAD', 'media_type': 'PHOTO'}, tok['access_token'], js=True)
        mode = 'brouillon dans TikTok'
    pid = r['data']['publish_id']
    for _ in range(30):
        st = req(API + '/post/publish/status/fetch/', {'publish_id': pid}, tok['access_token'], js=True).get('data', {})
        if st.get('status') in ('PUBLISH_COMPLETE', 'SEND_TO_USER_INBOX'): return {'id': pid, 'mode': mode, 'statut': st.get('status')}
        if st.get('status') == 'FAILED': raise RuntimeError('TikTok a refusé les photos : ' + str(st.get('fail_reason')))
        time.sleep(6)
    return {'id': pid, 'mode': mode, 'statut': 'en cours'}

if MODE == 'verifier':
    c = createur(tok); etat({'connexion': 'OK', 'compte': c.get('creator_username'), 'confidentialite_possible': c.get('privacy_level_options')})
    if os.environ.get('TIKTOK_TEST'):  # essai de publication demandé
        p = next(x for x in json.load(open(PLAN, encoding='utf-8')) if x['id'] == os.environ['TIKTOK_TEST'])
        try: etat({'essai ' + p['id']: publier_video(p) if p.get('type') == 'reel' else publier_photos(p)})
        except Exception as e: etat({'essai ' + p['id']: 'échec : ' + str(e)[:500]})
    sys.exit(0)

# Publication des contenus TikTok arrivés à échéance
plan = json.load(open(PLAN, encoding='utf-8')); done = json.load(open(DONE, encoding='utf-8')) if os.path.exists(DONE) else {}
now = datetime.now(ZoneInfo('Europe/Paris')); changed = False; errors = []
for p in plan:
    if 'tiktok' not in p.get('reseaux', []): continue
    when = datetime.fromisoformat(p['date']).replace(tzinfo=ZoneInfo('Europe/Paris'))
    if when > now or (now - when).total_seconds() > 20 * 3600 or not (8 * 60 <= now.hour * 60 + now.minute <= 19 * 60 + 15): continue  # jamais après 19 h
    d = done.setdefault(p['id'], {})
    if d.get('tiktok') or d.get('tiktok_echecs', 0) >= 2: continue
    try:
        d['tiktok'] = publier_video(p) if p.get('type') == 'reel' else publier_photos(p); changed = True
        print('::notice::%s publié sur TikTok' % p['id'])
    except Exception as e:
        d['tiktok_echecs'] = d.get('tiktok_echecs', 0) + 1; changed = True; errors.append('%s : %s' % (p['id'], e)); print('::error::' + str(e)[:600])
if changed: json.dump(done, open(DONE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
if time.time() > charger()['refresh_expire'] - 15 * 86400: errors.append('La connexion TikTok expire dans moins de 15 jours : écrivez « reconnecter TikTok » à Claude.')
if errors:
    print('\n'.join(errors)); sys.exit(1)
