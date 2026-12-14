# Desarrollado por lucianobaez@outlook.com
# Luchonet 2003 www.luchonet.com.ar/biometria/huellas.htm

"""La red: una U-Net chica (tres reducciones a la mitad) con cinco salidas por píxel."""
import torch
from torch import nn

SALIDAS = ("contacto", "minucia", "bifurcacion", "cos", "sin")


def _bloque(a, b):
    return nn.Sequential(nn.Conv2d(a, b, 3, padding=1, bias=False), nn.BatchNorm2d(b), nn.ReLU(inplace=True),
                         nn.Conv2d(b, b, 3, padding=1, bias=False), nn.BatchNorm2d(b), nn.ReLU(inplace=True))


class RedMinucias(nn.Module):
    """Entrada (n, 1, h, w) con h y w múltiplos de 8. Salida (n, 5, h, w): logits de contacto, minucia y
    bifurcación, y coseno y seno de la dirección (sin normalizar)."""

    def __init__(self, c=16):
        super().__init__()
        self.e1, self.e2, self.e3 = _bloque(1, c), _bloque(c, 2 * c), _bloque(2 * c, 4 * c)
        self.medio = _bloque(4 * c, 8 * c)
        self.s3 = nn.ConvTranspose2d(8 * c, 4 * c, 2, stride=2)
        self.d3 = _bloque(8 * c, 4 * c)
        self.s2 = nn.ConvTranspose2d(4 * c, 2 * c, 2, stride=2)
        self.d2 = _bloque(4 * c, 2 * c)
        self.s1 = nn.ConvTranspose2d(2 * c, c, 2, stride=2)
        self.d1 = _bloque(2 * c, c)
        self.cabeza = nn.Conv2d(c, len(SALIDAS), 1)
        self.pool = nn.MaxPool2d(2)
        with torch.no_grad():
            self.cabeza.bias[1] = -4.6      # al principio, casi ningún píxel es minucia (como en CenterNet)

    def forward(self, x):
        a = self.e1(x)
        b = self.e2(self.pool(a))
        c = self.e3(self.pool(b))
        m = self.medio(self.pool(c))
        c = self.d3(torch.cat([self.s3(m), c], 1))
        b = self.d2(torch.cat([self.s2(c), b], 1))
        a = self.d1(torch.cat([self.s1(b), a], 1))
        return self.cabeza(a)


def perdida(salida, t, valida, cerca):
    """Suma de: contacto (entropía cruzada), calor de minucias (focal de CenterNet, solo donde la verdad
    existe), tipo (entropía cruzada) y dirección (1 - coseno del error), estas dos cerca de las minucias."""
    f = nn.functional
    l_cont = f.binary_cross_entropy_with_logits(salida[:, 0], t[:, 0])
    p = torch.sigmoid(salida[:, 1]).clamp(1e-4, 1 - 1e-4)
    y = t[:, 1]
    pos = (y > 0.99).float() * valida
    neg = (1 - (y > 0.99).float()) * valida
    focal = -(pos * (1 - p) ** 2 * torch.log(p) + neg * (1 - y) ** 4 * p ** 2 * torch.log(1 - p))
    l_min = focal.sum() / pos.sum().clamp(min=1)
    n = cerca.sum().clamp(min=1)
    l_tipo = (f.binary_cross_entropy_with_logits(salida[:, 2], t[:, 2], reduction="none") * cerca).sum() / n
    norma = torch.sqrt(salida[:, 3] ** 2 + salida[:, 4] ** 2 + 1e-6)
    cos_err = (salida[:, 3] * t[:, 3] + salida[:, 4] * t[:, 4]) / norma
    l_dir = ((1 - cos_err) * cerca).sum() / n
    return l_cont + l_min + 0.5 * l_tipo + l_dir, {"contacto": l_cont.item(), "minucia": l_min.item(),
                                                    "tipo": l_tipo.item(), "direccion": l_dir.item()}
