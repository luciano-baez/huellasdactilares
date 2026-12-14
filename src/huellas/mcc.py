# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""Minutia Cylinder-Code (MCC): Cappelli, Ferrara y Maltoni, «Minutia Cylinder-Code: a new representation
and matching technique for fingerprint recognition», IEEE TPAMI 32(12), 2010. Sección 09 del sitio.

Cada minucia se describe con un «cilindro»: una grilla de NS × NS celdas espaciales, centrada en la minucia y
girada según su dirección, por ND celdas de dirección. Cada celda acumula cuántas minucias vecinas hay cerca
de ese punto con esa dirección relativa (contribuciones gaussianas). Como la grilla se mueve y gira con la
minucia, dos cilindros se comparan celda por celda, sin alinear las impresiones. La deformación de la piel
afecta poco porque cada cilindro solo mira un entorno de radio R.

Comparación global: similitud entre todos los pares de cilindros (matriz Γ), asignación uno a uno de los
mejores pares y consolidación por relajación (LSS-R): un par se refuerza si los demás pares son geométricamente
compatibles con él (distancias y ángulos relativos parecidos en las dos impresiones).
"""
from __future__ import annotations

import math

import numpy as np

# parámetros del artículo para 500 ppp
DEFECTO = dict(R=70.0, NS=16, ND=6, sigma_s=28 / 3, sigma_d=2 * math.pi / 9, mu_psi=0.01, tau_psi=400.0,
               omega=50.0, min_vc=0.75, min_m=2, min_me=0.60, delta_theta=math.pi / 2,
               min_np=4, max_np=12, mu_p=20.0, tau_p=0.4,
               n_rel=5, w_r=0.5, mu1=5.0, tau1=-8 / 5, mu2=math.pi / 12, tau2=-30.0, mu3=math.pi / 12, tau3=-30.0)


def _dphi(a):
    """Diferencia de ángulos llevada a [-π, π)."""
    return (np.asarray(a) + np.pi) % (2 * np.pi) - np.pi


def _sigmoide(v, mu, tau):
    return 1.0 / (1.0 + np.exp(np.clip(-tau * (v - mu), -60, 60)))


def _erf(x):
    """Función error (Abramowitz y Stegun 7.1.26, error < 1,5e-7), para no depender de scipy."""
    x = np.asarray(x, float)
    s = np.sign(x)
    x = np.abs(x)
    t = 1.0 / (1.0 + 0.3275911 * x)
    y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * np.exp(-x * x)
    return s * y


def _envolvente(P):
    from .comparacion import _envolvente as env
    return env(P)


def _dentro(P, poli, margen):
    from .comparacion import _dentro as den
    return den(P, poli, margen)


class Cilindros:
    """Los cilindros de una plantilla: valores (n, NS·NS·ND) con 0 en las celdas no válidas, validez de cada
    celda, qué cilindros son válidos, y las minucias (n, 3) a las que pertenecen."""

    def __init__(self, valores, validas, valido, minucias):
        self.valores, self.validas, self.valido, self.minucias = valores, validas, valido, minucias

    def __len__(self):
        return len(self.minucias)


def cilindros(M, R=70.0, NS=16, ND=6, sigma_s=28 / 3, sigma_d=2 * math.pi / 9, mu_psi=0.01, tau_psi=400.0,
              omega=50.0, min_vc=0.75, min_m=2, **_):
    """Calcula los cilindros de un arreglo de minucias M (n, 3): x, y, ángulo."""
    M = np.asarray(M, float).reshape(-1, 3)
    n = len(M)
    ds = 2 * R / NS
    dd = 2 * np.pi / ND
    ij = (np.arange(NS) - (NS - 1) / 2) * ds                      # coordenadas propias de las celdas
    u, v = np.meshgrid(ij, ij, indexing="ij")
    u, v = u.ravel(), v.ravel()                                    # (NS²,)
    en_circulo = np.hypot(u, v) <= R
    phi_k = -np.pi + (np.arange(ND) + 0.5) * dd                   # centro de cada celda de dirección
    casco = _envolvente(M[:, :2]) if n >= 3 else np.zeros((0, 2))
    valores = np.zeros((n, NS * NS, ND))
    validas = np.zeros((n, NS * NS), bool)
    valido = np.zeros(n, bool)
    total_celdas = int(en_circulo.sum())
    norm_s = 1.0 / (sigma_s * math.sqrt(2 * math.pi))
    for m in range(n):
        x, y, t = M[m]
        c, s = math.cos(t), math.sin(t)
        px = x + c * u - s * v
        py = y + s * u + c * v
        val = en_circulo & _dentro(np.stack([px, py], 1), casco, omega) if len(casco) >= 3 else en_circulo
        validas[m] = val
        # vecinas que pueden aportar: a menos de R + 3σS de la minucia
        d = np.hypot(M[:, 0] - x, M[:, 1] - y)
        vec = np.nonzero((d <= R + 3 * sigma_s) & (np.arange(n) != m))[0]
        if val.sum() < min_vc * total_celdas or len(vec) < min_m:
            continue
        valido[m] = True
        # contribución espacial (celdas × vecinas): solo vecinas a menos de 3σS de cada celda
        dist = np.hypot(px[:, None] - M[vec, 0][None, :], py[:, None] - M[vec, 1][None, :])
        cs = np.where(dist <= 3 * sigma_s, norm_s * np.exp(-dist ** 2 / (2 * sigma_s ** 2)), 0.0)
        # contribución direccional (vecinas × ND): integral de la gaussiana sobre cada celda de dirección
        alfa = _dphi(phi_k[None, :] - _dphi(t - M[vec, 2])[:, None])
        k = 1.0 / (sigma_d * math.sqrt(2))
        cd = 0.5 * (_erf((alfa + dd / 2) * k) - _erf((alfa - dd / 2) * k))
        valores[m] = _sigmoide(cs @ cd, mu_psi, tau_psi) * val[:, None]
    return Cilindros(valores.reshape(n, -1), np.repeat(validas, ND, axis=1), valido, M)


def similitudes(CA, CB, min_me=0.60, delta_theta=math.pi / 2, NS=16, ND=6, R=70.0, **_):
    """Matriz Γ (nA, nB) de similitud local entre cilindros, en [0, 1]."""
    a, b = CA.valores, CB.valores
    va, vb = CA.validas.astype(float), CB.validas.astype(float)
    comunes = va @ vb.T
    a2, b2 = a * a, b * b
    na2 = a2 @ vb.T                       # ‖a restringido a las celdas comunes‖²
    nb2 = va @ b2.T
    ab = a @ b.T
    dif = np.sqrt(np.maximum(na2 + nb2 - 2 * ab, 0))
    suma = np.sqrt(na2) + np.sqrt(nb2)
    g = np.where(suma > 0, 1 - dif / np.where(suma > 0, suma, 1), 0.0)
    ij = (np.arange(NS) - (NS - 1) / 2) * (2 * R / NS)
    total = int((np.hypot(*np.meshgrid(ij, ij)) <= R).sum()) * ND
    ok = comunes >= min_me * total
    ok &= np.abs(_dphi(CA.minucias[:, None, 2] - CB.minucias[None, :, 2])) <= delta_theta
    ok &= CA.valido[:, None] & CB.valido[None, :]
    return np.where(ok, g, 0.0)


def _asignar(G, n):
    """Pares uno a uno de mayor similitud (voraz), hasta n."""
    orden = np.argsort(-G, axis=None, kind="stable")
    usadas_a, usadas_b, pares = set(), set(), []
    for k in orden:
        i, j = divmod(int(k), G.shape[1])
        if G[i, j] <= 0 or len(pares) >= n:
            break
        if i not in usadas_a and j not in usadas_b:
            usadas_a.add(i)
            usadas_b.add(j)
            pares.append((i, j))
    return pares


def puntaje(CA, CB, G, min_np=4, max_np=12, mu_p=20.0, tau_p=0.4, n_rel=5, w_r=0.5,
            mu1=5.0, tau1=-8 / 5, mu2=math.pi / 12, tau2=-30.0, mu3=math.pi / 12, tau3=-30.0, **_):
    """Puntaje global LSS-R. Devuelve (puntaje, pares elegidos)."""
    nA, nB = int(CA.valido.sum()), int(CB.valido.sum())
    if nA == 0 or nB == 0:
        return 0.0, []
    n_p = min_np + int(round(_sigmoide(min(nA, nB), mu_p, tau_p) * (max_np - min_np)))
    pares = _asignar(G, min(nA, nB))
    if not pares:
        return 0.0, []
    ia = np.array([p[0] for p in pares])
    ib = np.array([p[1] for p in pares])
    lam0 = G[ia, ib]
    nr = len(pares)
    if nr > 1:
        A, B = CA.minucias[ia], CB.minucias[ib]

        def geometria(P):
            dx = P[None, :, 0] - P[:, None, 0]
            dy = P[None, :, 1] - P[:, None, 1]
            d = np.hypot(dx, dy)
            dt = _dphi(P[:, None, 2] - P[None, :, 2])
            dr = _dphi(P[:, None, 2] - np.arctan2(dy, dx))
            return d, dt, dr

        da, ta, ra = geometria(A)
        db, tb, rb = geometria(B)
        rho = (_sigmoide(np.abs(da - db), mu1, tau1) * _sigmoide(np.abs(_dphi(ta - tb)), mu2, tau2)
               * _sigmoide(np.abs(_dphi(ra - rb)), mu3, tau3))
        np.fill_diagonal(rho, 0.0)
        lam = lam0.copy()
        for _ in range(n_rel):
            lam = w_r * lam + (1 - w_r) * (rho @ lam) / (nr - 1)
    else:
        lam = lam0
    eficiencia = lam / np.maximum(lam0, 1e-12)
    elegidos = np.argsort(-eficiencia, kind="stable")[:n_p]
    return float(lam[elegidos].mean()), [pares[k] for k in elegidos]


def comparar_arreglos(A, B, **param):
    p = {**DEFECTO, **param}
    CA, CB = cilindros(A, **p), cilindros(B, **p)
    G = similitudes(CA, CB, **p)
    return puntaje(CA, CB, G, **p)
