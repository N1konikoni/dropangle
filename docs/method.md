# Method

- [The shape of a drop](#the-shape-of-a-drop)
- [From the photo to the outline](#from-the-photo-to-the-outline)
- [The substrate line](#the-substrate-line)
- [The fit](#the-fit)
- [Gravity without a scale](#gravity-without-a-scale)
- [The uncertainty](#the-uncertainty)
- [Checks](#checks)
- [Why it is done this way](#why-it-is-done-this-way)
- [Other methods](#other-methods)
- [References](#references)

This page explains how dropangle gets an angle from a photo, and why each step is done the way it is.
[Accuracy](accuracy.md) says how well it works.

## The shape of a drop

At rest, the pressure inside a drop is balanced by the curvature of its surface, and grows downwards by the weight
of the liquid. For a drop that is round seen from above, this gives the Young-Laplace equation. With *x* the
distance from the axis, *z* the depth below the top, *φ* the slope of the surface, *s* the length along it and *b*
the radius of curvature at the top:

```math
\frac{d\varphi}{ds} = \frac{2}{b} + \frac{z}{\ell^2} - \frac{\sin\varphi}{x}, \qquad
\frac{dx}{ds} = \cos\varphi, \qquad \frac{dz}{ds} = \sin\varphi, \qquad \ell = \sqrt{\frac{\gamma}{\rho g}}
```

*ℓ* is the capillary length: 2.73 mm for water at 20 °C (surface tension γ = 72.8 mN/m, density ρ = 998.2 kg/m³).
Divided by *b*, the shape depends on one number only, β = (b/ℓ)². At β = 0 the drop is a sphere. The larger the
drop or the denser the liquid, the larger β and the flatter the drop. The contact angle is φ where the surface
meets the substrate.

A circle is the case β = 0. For a water drop of 72°, a circle fitted to one side reads low by 1.5° at 4 µL, 2.3° at
8 µL and 2.9° at 12 µL. `benchmark/gravity_study.py` computes this.

## From the photo to the outline

The image is smoothed by a Gaussian of 1 px. The outline is the line of constant gray halfway between the bright
background and the dark drop, found between the pixels by interpolation. Halfway is where the edge of a dark object
lies when blur is symmetric, however strong the blur. Bright spots inside the drop do not belong to the outline, nor
does a needle.

The halfway rule assumes that gray follows light in proportion. Many cameras store a gamma curve instead, which
moves the line inwards, into the drop. Undoing a gamma of 2.2 on the 48 photographs of this repository makes the drops
2.5 px wider and lowers the angles by 0.6° on average and 1.1° at most when the volume is given, and by 0.8 and 1.7°
without it. dropangle cannot see from a photo whether this applies.

## The substrate line

A straight line is fitted to the edge of the substrate beside the drop, 40 px or more on each side, and may be
tilted. Where the drop overhangs in a dim glow, the line runs through the ends of the gaps below it. Where a
reflection as dark as the drop hangs below it, the outline is mirror-symmetric about the contact line and has a corner
there, and the line runs through the corners.

The step that costs most accuracy is this one. One pixel of height changes the angle by 0.3° on average on the 48
photographs, and by more on small drops and at high angles.

## The fit

Each side is fitted by itself, so the two angles may differ. They share the substrate line and, without a scale, the
estimate of gravity. The fit uses the outline from the top of the drop
down to the foot, the flatter fillet that many photos show just above the substrate. It moves the top of the shape
and its size *b* until the sum of the squared distances of the outline from the shape, measured at right angles to it, is
smallest. β follows from *b* and the capillary length in pixels, and is repeated until the two agree. The angle is
read where the fitted shape meets the substrate line.

The scale that turns the capillary length into pixels comes from `--scale`, from the needle, or from the volume: the
outline turned about its axis has a volume in cubic pixels, which must equal the volume given.

## Gravity without a scale

Without a scale, the outline itself has to say how much gravity flattens the drop. Both sides share one capillary
length in pixels, 1/x. For every x on a grid, both sides are fitted, and

```math
J(x) = \frac{SSR(x)}{2 \cdot 128\,\sigma^2} + \frac{\left(\ln V(x) - \ln 2.5\right)^2}{2 \cdot 1.4^2}
```

is evaluated. SSR is the sum of the squared distances, σ² their variance at the best fit, and V(x) the volume in µL that the
drop would have for this liquid. The factor 128 stands for the fact that neighbouring outline points share their error.
The second term says that drops of 0.6 to 10 µL are more likely than others; it matters only where the outline
decides little. The x with the smallest J is used, and exp(−J) weighs the others for the uncertainty.

Very flat drops, with β above 25, hardly differ in shape: by hundredths of a pixel. For them the grid goes on to
β = 1600, but the result counts only when the outline follows the shape as closely as its noise allows. A little haze
at the foot of the drop would otherwise pass for more gravity.

## The uncertainty

It adds two parts in quadrature:

1. Half the range of the angle when the fit window is moved by 5 % of the drop's height at either end, and the
   substrate line by 1 px up and down, or by more where the line is doubtful.
2. Without a scale, the spread of the angle over the plausible capillary lengths, and half the change of the angle
   between the capillary lengths that the left and the right side ask for by themselves. The sides are two measurements
   of one gravity, so their disagreement shows errors of the outline that the first term does not.

It covers random errors of the outline and small errors of the line. It does **not** cover errors that the photo does
not show or that shift every angle alike:

| not covered | size |
|---|---|
| the camera looks down on the substrate | [up to 7° at 2° of tilt](accuracy.md#a-camera-that-looks-down) |
| the wrong liquid, with a scale or volume | [10° in one example](accuracy.md#the-wrong-liquid) |
| the substrate line on the wrong edge | 10° and more |
| a drop that is not round seen from above | [up to 31°](accuracy.md#drops-that-are-not-round-seen-from-above) |
| a gamma curve in the photo | about 0.6°, up to 1.7° |
| the outline drawn a pixel too far out in every photo of a series | 0.1 to 0.3° on the 48 photographs, up to 2.4° above 120° |

## Checks

The warnings look for signs of these errors. The two that need an explanation:

- `edge_below_baseline`. When the camera looks down, the substrate line is found at the far edge of the substrate, which
  cuts off the foot of the drop. What is left is still the shape of a drop, so the fit is perfect and the angle wrong.
  But the front of the drop's base then shows below the line, as a faint step in gray under the drop that does not go
  on beside it.
- `poor_fit`. A drop that is not round, or a liquid, scale or volume that does not belong to it, leaves a smooth bend
  between the outline and the fit. The warning comes when that bend is 12 times the scatter of the outline or more.

## Why it is done this way

| choice | instead of | reason |
|---|---|---|
| Young-Laplace as the default | a circle | on 290 synthetic images the average error is 0.62° against 7.32°. The outlines of the 48 photographs ask for gravity too: 12.9 m/s² (95 % interval 11.9 to 14.0), and a circle means 0. That this is above the true 9.81 [is not explained](accuracy.md#how-auto-differs-from-the-angles-drawn-by-hand) |
| both sides share one gravity, but not one top | one shape for both sides | with one shared top, the estimate of gravity comes 0.09° closer to the angle measured with the volume on the POM and PTFE photographs. But the error on the Alkhalid images grows by 0.12° (interval 0.08 to 0.16), and on SOREC it stays the same |
| the fit leaves out the foot | a tangent at the contact point | the lowest pixels hold blur and reflections; a tangent follows them. Moving the start of the fit from 10 to 40 % of the height changes the angle by 0.1° on average, and by up to 1.2° on single photographs |
| the side is extrapolated to the line | the angle at the lowest visible point | the lowest point depends on contrast, the line does not |
| the uncertainty is not scaled up to fit other programs' angles | a factor of 2 to 3 | the difference to another method is not an error. Against exact angles, 99 % lie within twice the uncertainty on the two public sets, and 85 % on images that dropangle was not developed on |

## Other methods

| method | gravity | what the user has to give | where it goes wrong |
|---|---|---|---|
| Tangent or polynomial at the contact point | no matter | the line, the number of pixels | follows blur and glare at the foot |
| Circle | left out | the line | reads low, more so on large drops and above 90° |
| Ellipse | in part | the line | up to 1° low on water drops of 2 to 12 µL below 90°; fails above about 120° |
| ADSA, Young-Laplace | yes | the scale and the liquid | needs a round drop; the angle still depends on the line |
| DropSnake | no model; follows the outline | some points by hand | depends on the operator |
| LB-ADSA | yes, to first order | start values by hand, the scale and the liquid | large drops at high angles |
| dropangle | yes; without a scale, estimated from the outline | nothing, or the volume, scale or needle width | [here](accuracy.md#known-weak-spots) |

Several of these were run on the same images as dropangle:
[comparison with other programs](accuracy.md#comparison-with-other-programs).

## References

- Rotenberg, Boruvka, Neumann (1983). Determination of surface tension and contact angle from the shapes of
  axisymmetric fluid interfaces. J. Colloid Interface Sci. 93, 169. https://doi.org/10.1016/0021-9797(83)90396-X
- Hoorfar, Neumann (2006). Recent progress in Axisymmetric Drop Shape Analysis (ADSA). Adv. Colloid Interface Sci.
  121, 25. https://doi.org/10.1016/j.cis.2006.06.001
- Stalder et al. (2006). A snake-based approach to accurate determination of both contact points and contact angles.
  Colloids Surf. A 286, 92. https://doi.org/10.1016/j.colsurfa.2006.03.008
- Stalder et al. (2010). Low-bond axisymmetric drop shape analysis for surface tension and contact angle measurements
  of sessile drops. Colloids Surf. A 364, 72. https://doi.org/10.1016/j.colsurfa.2010.04.040
- Lubarda, Talke (2011). Analysis of the equilibrium droplet shape based on an ellipsoidal droplet model. Langmuir 27,
  10705. https://doi.org/10.1021/la202077w
- Vuckovac et al. (2019). Uncertainties in contact angle goniometry. Soft Matter 15, 7089.
  https://doi.org/10.1039/c9sm01221d
- Johnson, Mangolini (2024). Effect of camera parallax angle on the accuracy of static contact angle measurements.
  Langmuir 40, 5090. https://doi.org/10.1021/acs.langmuir.3c03684
