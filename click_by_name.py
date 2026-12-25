"""Clic por nombre: "botón guardar", "clicar en aceptar", "opción archivo".

Busca en la ventana activa (en sus ventanas de render y en sus menús abiertos) un elemento clicable con ese nombre, sin mayúsculas
ni acentos, y hace clic SOLO si hay uno. Un clic equivocado en "Eliminar" es peor que no hacer nada: ante la
duda se avisa y el usuario elige con los números. En la duda entra que:
  - haya varios con el mismo nombre;
  - no haya dado tiempo a mirar toda la ventana (podría haber otro);
  - el nombre solo se parezca. "Se parece" exige palabras ENTERAS y al menos 4 letras («sí» no es "Siguiente"),
    un elemento clicable (no un título ni un texto) y que no cambie el sentido («excluir» no es "Não excluir"
    ni "Excluir permanentemente").
El marco de la ventana (cerrar, minimizar...) queda fuera: tiene sus propias órdenes.
"""
import collections
import ctypes
import os
import re
import threading
import time
from ctypes import wintypes

import buttons_rules as br
import numbered_buttons as nb

MIN_PARTIAL_LETTERS = 4
_NEGATIONS = {"nao", "not", "sin", "sem", "nunca", "don"}      # y "no" al principio: en portugués "no" también es "en el"
_IRREVERSIBLE = {"eliminar", "borrar", "excluir", "apagar", "deletar", "delete", "remove", "remover", "quitar", "vaciar", "esvaziar",
                 "desinstalar", "uninstall", "formatear", "formatar", "enviar", "send", "publicar", "pagar", "comprar", "buy", "pay",
                 "cerrar", "fechar", "close", "salir", "sair", "exit", "descartar", "discard", "cancelar", "cancel"}


def name_kind(real, wanted):
    """'exact', 'partial' o None: cómo se corresponde el nombre `real` de un elemento con lo que se dijo."""
    without_shortcut = re.sub(r"\s*\([^)]*\)\W*$", "", real or "") or real   # "Enviar (Ctrl-Enter)"
    real_words, words = (re.findall(r"\w+", br._fold(text or "")) for text in (without_shortcut, wanted))
    if not words or not real_words:
        # nombres sin letras ("+", "...")
        return "exact" if (real or "").strip() and (real or "").strip() == (wanted or "").strip() else None
    if real_words == words:
        return "exact"
    negated = (_NEGATIONS & set(real_words)) - set(words) or (real_words[0] == "no" and words[0] != "no")
    if len("".join(words)) < MIN_PARTIAL_LETTERS or negated or _IRREVERSIBLE & set(real_words):
        return None
    size = len(words)
    return "partial" if any(real_words[i:i + size] == words for i in range(len(real_words) - size + 1)) else None


class Candidate:
    __slots__ = ("element", "name", "point", "rect", "is_content", "interactive", "kind", "ctype", "window")

    def __init__(self, element, name, point, rect, is_content, interactive, kind, ctype, window):
        self.ctype, self.window = ctype, window   # window: su menú o lista; None = la principal
        self.element, self.name, self.point, self.rect = element, name, point, rect
        self.is_content, self.interactive, self.kind = is_content, interactive, kind


def search(hwnd, area, wanted):
    """(candidatos visibles, ¿se miró toda la ventana?)."""
    _, uia = nb.load_uia()
    cache = nb._make_cache(uia)
    walker = uia.RawViewWalker
    queue = collections.deque([nb._Node(uia.ElementFromHandleBuildCache(hwnd, cache))])
    for render in nb.render_windows(hwnd):
        try:
            element = uia.ElementFromHandleBuildCache(render, cache)
            if element:
                queue.append(nb._Node(element, in_doc=True))
        except Exception:
            pass
    handles = [None]
    areas = [area]                      # la ventana y, después, cada menú o lista abierto en ventana propia
    for handle in nb.loose_windows(hwnd):
        try:
            node = nb._Node(uia.ElementFromHandleBuildCache(handle, cache))
            areas.append(nb.window_rect(handle))
            handles.append(handle)
            node.loose = len(areas) - 2
            queue.appendleft(node)      # primero: el mismo menú puede colgar también de la ventana
        except Exception:
            pass
    found, points, names = [], [], []
    started, visited = time.time(), 0

    def in_time():
        return time.time() - started < nb.BFS_BUDGET and visited < nb.MAX_NODES

    while queue and in_time():
        node = queue.popleft()
        try:
            parent_type, parent_rect = node.el.CachedControlType, nb._cached_rect(node.el)
        except Exception:
            parent_type, parent_rect = 0, br.Rect()
        try:
            child = walker.GetFirstChildElementBuildCache(node.el, cache)
        except Exception:
            continue
        menu = nb.menu_of_options(walker, child, cache, parent_type, parent_rect, areas[1:])
        while child and in_time():
            visited += 1
            try:
                ctype, rect = child.CachedControlType, nb._cached_rect(child)
                rect_valid = rect.width > 1 and rect.height > 1
                loose = br.loose_window_of(parent_type, parent_rect, rect, node.loose, areas[1:], menu) if rect_valid else node.loose
                area_here = areas[loose + 1]
                # como en la 1.5 no se poda ningún tipo (la barra de menús guarda "Archivo", "Editar"...)
                if not rect_valid or rect.intersects(area_here) or br.frame_of_loose_window(ctype, loose):
                    name = child.CachedName or ""
                    center = (rect.x + rect.width // 2, rect.y + rect.height // 2)
                    kind = name_kind(name, wanted) if rect_valid and ctype not in br.CONTAINER_TYPES else None
                    interactive = kind is not None and br.is_interactive(ctype, bool(child.CachedIsKeyboardFocusable))
                    frame = not node.in_doc and center[1] < area.y + nb.BAND_TOP_PX and br.is_caption_name(name)
                    if ((kind == "exact" or (kind and interactive)) and not frame and child.CachedIsEnabled
                            and (not child.CachedIsOffscreen or br.is_open_option(ctype, parent_type, rect, loose, node.loose, areas[1:]))
                            and area_here.contains_point(*center)
                            and not br.is_duplicate(points, names, center, name)):
                        points.append(center)
                        names.append(name)
                        found.append(Candidate(child, name, center, rect, node.in_doc, interactive, kind, ctype, handles[loose + 1]))
                    below = nb._Node(child, in_doc=node.in_doc or ctype == br.DOCUMENT)
                    below.loose = loose
                    queue.append(below)
            except Exception:
                pass   # el elemento desapareció a mitad de camino
            child = nb._next(walker, child, cache)
        if child:
            return found, False
    return found, not queue


def choose(candidates):
    """Los que quedan tras preferir el nombre exacto y, entre ellos, lo clicable: un texto "Archivo" junto al
    botón "Archivo" no es ambigüedad."""
    exact = [c for c in candidates if c.kind == "exact"]
    best = exact or candidates
    return [c for c in best if c.interactive] or best


def visible(hwnd, candidates):
    """Quita los que otra cosa tapa: una página guarda en el árbol diálogos escondidos con sus botones."""
    _, uia = nb.load_uia()
    precise, own_pid, result = nb.PrecisePoint(uia, hwnd), os.getpid(), []
    for candidate in candidates:
        verdict = "ERROR"
        if candidate.is_content:
            try:
                owner = nb.user32.WindowFromPoint(wintypes.POINT(*candidate.point))
                if not owner or nb.window_pid(owner) != own_pid:
                    verdict = precise.classify(candidate.point, candidate.element, candidate.rect, own_pid)
            except Exception:
                pass
        if verdict != "COVERED" or precise.island:   # WhatsApp: el punto atraviesa menús y diálogos
            result.append(candidate)
    return result


def _in_background(work, seconds):
    """(resultado, None) o (None, motivo): la voz nunca espera más de `seconds` por una ventana que no contesta."""
    box = {}

    def run():
        try:
            box["result"] = work()
        except Exception as exc:
            box["error"] = f"{type(exc).__name__}: {exc}"

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(seconds)
    if "result" in box:
        return box["result"], None
    return None, box.get("error", "tiempo agotado buscando el elemento")


def click_by_name(name):
    """Hace clic en el elemento llamado `name` de la ventana activa.

    Devuelve (estado, detalle): ("clicked", nombre) | ("none", None) | ("ambiguous", cuántos)
    | ("incomplete", None) | ("error", motivo).
    """
    name = (name or "").strip()
    if not name:
        return "error", "sin nombre"
    hwnd = nb.user32.GetForegroundWindow()
    if not hwnd:
        return "error", "sin ventana en primer plano"
    if nb.window_pid(hwnd) == os.getpid():
        return "error", "la ventana activa es el propio XULIA2"
    area = nb.window_rect(hwnd)

    def look():
        candidates, complete = search(hwnd, area, name)
        candidates = choose(candidates)
        return (visible(hwnd, candidates) if candidates else candidates), complete

    for attempt in range(2):   # Chromium: la primera consulta puede traer solo el marco
        result, error = _in_background(look, nb.ENUM_TIMEOUT)
        if error:
            return "error", error
        candidates, complete = result
        if candidates or nb.class_name(hwnd) != "Chrome_WidgetWin_1":
            break
        time.sleep(0.5)
    if len(candidates) > 1:
        return "ambiguous", len(candidates)
    if not complete:
        return "incomplete", None
    if not candidates:
        return "none", None
    if nb.user32.GetForegroundWindow() != hwnd:
        return "error", "la ventana cambió"
    target = candidates[0]
    before = wintypes.POINT()
    nb.user32.GetCursorPos(ctypes.byref(before))
    try:
        if nb.mouse_first(target, target.point, hwnd) or not nb.act_by_pattern(target.element):
            nb.physical_click(target.point)
            time.sleep(0.1)
            nb.user32.SetCursorPos(before.x, before.y)   # quien apunta con la cabeza no pierde su sitio
    except Exception as exc:
        return "error", str(exc)
    return "clicked", target.name
