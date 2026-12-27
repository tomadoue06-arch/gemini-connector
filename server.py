"""
Connecteur Claude <-> Gemini (images).
Claude appelle l'outil generate_image avec un prompt ; le serveur interroge Gemini
et renvoie l'image directement a Claude.

Variables d'environnement (a regler sur l'hebergeur, jamais dans le code) :
  GEMINI_API_KEY   ta cle Gemini
  SECRET_PATH      un mot de passe long dans l'adresse (ex: k39dj2...), pour que personne d'autre ne puisse utiliser ton connecteur
  GEMINI_MODEL     (optionnel) par defaut gemini-2.5-flash-image
"""
import base64, json, mimetypes, os, urllib.request, urllib.error
from pathlib import Path
from mcp.server.fastmcp import FastMCP, Image

KEY = os.environ.get("GEMINI_API_KEY", "")
SECRET = os.environ.get("SECRET_PATH", "change-moi")
MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash-image")
REFS = Path(__file__).parent / "refs"          # images de depart (plan.jpg ...)
OUT = Path(os.environ.get("OUT_DIR", "/tmp/sorties"))  # images generees
OUT.mkdir(parents=True, exist_ok=True)

mcp = FastMCP(
    "gemini-images",
    host="0.0.0.0",
    port=int(os.environ.get("PORT", "8000")),
    streamable_http_path=f"/{SECRET}/mcp",
    stateless_http=True,
)


def _trouver(nom):
    for dossier in (OUT, REFS):
        for p in dossier.glob(nom + "*"):
            if p.is_file():
                return p
    return None


def _inline(p):
    mime = mimetypes.guess_type(str(p))[0] or "image/png"
    return {"inline_data": {"mime_type": mime, "data": base64.b64encode(p.read_bytes()).decode()}}


@mcp.tool()
def lister_images() -> str:
    """Liste les images disponibles : celles de depart (refs) et celles deja generees."""
    refs = sorted(p.name for p in REFS.glob("*") if p.is_file())
    sorties = sorted(p.name for p in OUT.glob("*") if p.is_file())
    return json.dumps({"images_de_depart": refs, "images_generees": sorties}, ensure_ascii=False)


@mcp.tool()
def generate_image(prompt: str, nom: str, references: list[str] | None = None) -> Image:
    """Genere une image avec Gemini.
    prompt: description complete de l'image voulue.
    nom: nom a donner a l'image generee (ex: tacos_niveau_6), sans extension.
    references: noms d'images existantes (voir lister_images) que Gemini doit prendre comme base,
                par exemple ["plan", "tacos_niveau_5"]. Les images sont envoyees dans cet ordre.
    L'image est renvoyee a Claude et gardee sur le serveur sous ce nom."""
    if not KEY:
        raise RuntimeError("GEMINI_API_KEY n'est pas regle sur le serveur")
    parties = []
    for r in references or []:
        p = _trouver(r)
        if not p:
            raise RuntimeError(f"Image de reference introuvable : {r}")
        parties.append(_inline(p))
    parties.append({"text": prompt})
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    req = urllib.request.Request(
        url, data=json.dumps({"contents": [{"parts": parties}]}).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": KEY},
    )
    try:
        with urllib.request.urlopen(req, timeout=170) as r:
            rep = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Gemini a repondu {e.code} : {e.read().decode(errors='ignore')[:300]}")
    for cand in rep.get("candidates", []):
        for part in cand.get("content", {}).get("parts", []):
            d = part.get("inlineData") or part.get("inline_data")
            if d:
                data = base64.b64decode(d["data"])
                (OUT / f"{nom}.png").write_bytes(data)
                return Image(data=data, format="png")
    raise RuntimeError("Gemini n'a pas renvoye d'image : " + json.dumps(rep)[:300])


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
