# Notices

cad-apprentice is free to use under the [MIT License](LICENSE). Privacy: [PRIVACY.md](PRIVACY.md).

cad-apprentice is made for use with Autodesk Fusion. It is independent of Autodesk, Inc., and is not
made, endorsed or supported by Autodesk. Autodesk, Autodesk Fusion and Fusion 360 are registered
trademarks or trademarks of Autodesk, Inc., and/or its subsidiaries and/or affiliates in the USA
and/or other countries.

Bambu Studio, OrcaSlicer, ElegooSlicer, Snapmaker Orca, Creality Print, Anycubic Slicer Next,
PrusaSlicer, SuperSlicer and UltiMaker Cura are named only to say which slicers can open the 3D
print project. cad-apprentice is independent of their makers, who don't sponsor or
endorse it. Their names belong to their owners. The 3D print template
(`3dprinting/template_3mf/`) holds printer, print and filament settings saved by Bambu Studio,
with Bambu Lab's profile names.

The viewer ships with [three.js](https://threejs.org/) 0.170.0 (MIT License), in `viewer/three/`
with its license. It reads STEP files with
[occt-import-js](https://github.com/kovacsv/occt-import-js) 0.0.23, built on
[Open CASCADE Technology](https://dev.opencascade.org/) (OCCT), both under the GNU Lesser General
Public License 2.1. Its loader is in `viewer/occt/`, unchanged, with their licenses and a link to
their source ([viewer/occt/README.md](viewer/occt/README.md)); the library itself comes from
jsDelivr as a separate file you can replace with your own build
([viewer/README.md](viewer/README.md#online-libraries)). The rest of the kit
stays under the MIT License. Its 3D mouse support uses 3Dconnexion's 3DconnexionJS, which isn't in
the kit: the viewer gets it from jsDelivr when the driver answers, under
[3Dconnexion's SDK license](https://cdn.jsdelivr.net/npm/@3dconnexion/3dconnexionjs@0.8.1/LicenseAgreementSDK.txt):
3D input device development tools and related
technology are provided under license from 3Dconnexion. © 3Dconnexion 1992 - 2025. All rights
reserved.

LEGO® is a trademark of the LEGO Group of companies, which does not sponsor, authorize or endorse
this project. Other names are the trademarks of their owners.
