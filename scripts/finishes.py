"""Physically based surface finishes for the Cycles shop.

Use continuous stage-space UVs so adjacent keys, cheeks and panels cannot
share an identical patch of grain. Spun parts use object-local machining.
"""
from pathlib import Path
import math
import bpy

PBR=Path(__file__).resolve().parents[1]/'.cache'/'pbr'

def node(tree, kind, **props):
    n=tree.nodes.new('ShaderNode'+kind)
    for k,v in props.items():
        setattr(n,k,v)
    return n

def link(tree,start,sock,end,dest):
    tree.links.new(start.outputs[sock],end.inputs[dest])

def bitmap(path,raw=True):
    if not (PBR/path).is_file():
        raise RuntimeError("First run scripts/fetch-materials.sh to populate .cache/pbr/")
    img=bpy.data.images.load(str(PBR/path),check_existing=True)
    if raw:
        img.colorspace_settings.name='Non-Color'
    return img

# Source response means in linear-light RGB, measured roughness, field width,
# normal strength. Steel stock supplies the rolling marks on warm anodized
# alloy, with reflectance and clear oxide calibrated separately below.
MAPS={
 'stock':('Metal009_4K-JPG',(.288,.300,.314),.467,2130,.36),
 'bright':('Metal011_2K-JPG',(.332,.357,.376),.537,1390,.67),
 'spun':('Metal009_4K-JPG',(.288,.300,.314),.467,0,.067),
 'fibre':('Paper001_2K-JPG',(.91,.90,.89),.63,674,.14),
 'rubber':('Plastic001_2K-JPG',(.0044,.0103,.0194),.30,1643,.54),
 'lacquer':('Smear001_2K-JPG',(.011,.011,.011),.28,2027,.033),
 'walnut':('smoked_walnut_veneer',(.491,.319,.209),.706,1712,.56),
}

class Finishes:
    def material(self,name,rgb,metal=0,rough=.4,coat=0,maps='bright',diameter=0,
                 anisotropy=0,emission=None):
        prefix,albedo,mean,field,strength=MAPS[maps]
        m=bpy.data.materials.new(name)
        m.use_nodes=True
        t=m.node_tree
        p=t.nodes.get('Principled BSDF')
        p.inputs['Coat Weight'].default_value=coat
        p.inputs['Coat Roughness'].default_value=.225
        if emission:
            p.inputs['Emission Color'].default_value=(*emission[0],1)
            p.inputs['Emission Strength'].default_value=emission[1]
        coords=node(t,'TexCoord')
        space=node(t,'Mapping')
        if maps=='spun':
            # Bend the 4K rolling grain into a single tool path around
            # each spindle. The black cap and bright bearing use a finer
            # radial feed than the flange.
            xy=node(t,'SeparateXYZ')
            link(t,coords,'Object',xy,0)
            theta=node(t,'Math',operation='ARCTAN2')
            link(t,xy,1,theta,0)
            link(t,xy,0,theta,1)
            radial=node(t,'VectorMath',operation='MULTIPLY')
            radial.inputs[1].default_value=(1,1,0)
            link(t,coords,'Object',radial,0)
            length=node(t,'VectorMath',operation='LENGTH')
            link(t,radial,0,length,0)
            uv=node(t,'CombineXYZ')
            link(t,theta,0,uv,0)
            link(t,length,'Value',uv,1)
            space.inputs['Scale'].default_value=(1/math.tau,1/(diameter*1.55),1.)
            space.inputs['Location'].default_value=(.5,.181+diameter*.00039,0)
            link(t,uv,0,space,0)
        else:
            space.inputs['Scale'].default_value=(1/field,1/field,1/field)
            space.inputs['Location'].default_value=(.5,.5,0)
            if maps=='walnut':
                space.inputs['Rotation'].default_value=(0,0,math.pi/2)
                space.inputs['Location'].default_value=(.527,.264,0)
            elif maps=='stock':
                space.inputs['Scale'].default_value=(1/field,1/1280,1/field)
            link(t,node(t,'NewGeometry'),'Position',space,0)
        def sample(kind):
            if maps=='walnut':
                chan={'Color':'diff','Roughness':'rough','NormalGL':'nor_gl',
                      'Displacement':'disp'}[kind]
                path=f"{prefix}_{chan}_4k.jpg"
            else:
                path=f"{prefix}_{kind}.jpg"
            tex=node(t,'TexImage',image=bitmap(path,kind!='Color'))
            link(t,space,0,tex,0)
            return tex
        tint=node(t,'VectorMath',operation='MULTIPLY')
        tint.inputs[1].default_value=tuple(c/s for c,s in zip(rgb,albedo))
        link(t,sample('Color'),0,tint,0)
        # The oxide, resin tint or varnish is distinct from the underlying
        # scratched material. Keep the scratch component below the top coat.
        blend=node(t,'MixRGB',blend_type='MIX')
        blend.inputs[0].default_value={'rubber':.22,'lacquer':.035,'bright':.76,
                                       'stock':.81,'spun':.56}.get(maps,1.)
        blend.inputs[1].default_value=(*rgb,1)
        link(t,tint,0,blend,2)
        # The deep rack traps return light between the front plate, drum
        # and mechanics. Derive the cavity response from traced geometry.
        if maps in ('stock','bright','rubber','fibre','spun','walnut'):
            ao=node(t,'AmbientOcclusion',samples=4)
            ao.inputs['Distance'].default_value=59 if maps=='stock' else 34
            contrast=node(t,'Math',operation='POWER')
            contrast.inputs[1].default_value=2.1 if maps=='stock' else 1.18
            link(t,ao,'AO',contrast,0)
            occlude=node(t,'VectorMath',operation='SCALE')
            link(t,blend,0,occlude,0)
            link(t,contrast,0,occlude,'Scale')
            link(t,occlude,0,p,'Base Color')
        else:
            link(t,blend,0,p,'Base Color')
        adapt=node(t,'Math',operation='MULTIPLY_ADD')
        gain={'stock':.72,'rubber':.42,'lacquer':.15,'spun':.55}.get(maps,.64)
        adapt.inputs[1].default_value=gain
        adapt.inputs[2].default_value=rough-mean*gain
        link(t,sample('Roughness'),0,adapt,0)
        link(t,adapt,0,p,'Roughness')
        if maps in ('stock','bright','spun'):
            reflect=node(t,'Math',operation='MULTIPLY')
            reflect.inputs[1].default_value=metal
            link(t,sample('Metalness'),0,reflect,0)
            link(t,reflect,0,p,'Metallic')
        else:
            p.inputs['Metallic'].default_value=metal
        if maps=='spun':
            n=node(t,'Bump')
            n.inputs['Strength'].default_value=.68
            n.inputs['Distance'].default_value=strength * min(1.,diameter/405)
            link(t,sample('Displacement'),0,n,'Height')
        else:
            n=node(t,'NormalMap',space='TANGENT')
            n.inputs['Strength'].default_value=strength
            link(t,sample('NormalGL'),0,n,'Color')
        if maps=='walnut':
            relief=node(t,'Bump')
            relief.inputs['Strength'].default_value=.38
            relief.inputs['Distance'].default_value=.66
            link(t,sample('Displacement'),0,relief,'Height')
            link(t,n,0,relief,'Normal')
            n=relief
        link(t,n,0,p,'Normal')
        if anisotropy:
            (p.inputs.get('Anisotropic') or p.inputs['Anisotropic IOR Level']).default_value=anisotropy
            if maps=='spun':
                # Per-shading-point tangent avoids interpolation across the
                # long triangles formed by the kidney-shaped punch-outs.
                cross=node(t,'VectorMath',operation='CROSS_PRODUCT')
                cross.inputs[1].default_value=(0,0,1)
                link(t,coords,'Object',cross,0)
                tangent=node(t,'VectorMath',operation='NORMALIZE')
                link(t,cross,0,tangent,0)
            else:
                tangent=node(t,'Tangent',direction_type='UV_MAP',axis='Z')
            link(t,tangent,0,p,'Tangent')
        return m

    def materials(self):
        m=self.material
        self.panel=m('Hairline anodized alloy',(.67,.658,.61),.903,.325,.13,'stock',anisotropy=.43)
        self.key=m('Satin extruded aluminium',(.67,.68,.67),.86,.294,.11,'stock',anisotropy=.32)
        self.reel=m('Turned duralumin',(.672,.681,.69),.975,.245,.028,'spun',504,.967)
        self.steel=m('Polished nickel',(.57,.59,.6),.97,.172)
        self.silver=m('Bright cut edge',(.8,.794,.77),.96,.218)
        self.gun=m('Oxidized steel',(.127,.135,.142),.8,.305)
        self.charcoal=m('Black enamel',(.032,.036,.04),.48,.34,.14,'rubber')
        self.rubber=m('Neoprene',(.012,.013,.014),.01,.59,0,'rubber')
        self.black=m('Blacked aluminium',(.012,.014,.016),.45,.345)
        self.dark=m('Deep recess',(.0015,.0018,.002),0,.87,0,'rubber')
        self.shiny=m('Piano lacquer',(.008,.009,.009),.15,.21,.32,'lacquer')
        self.gold=m('Aged brass',(.54,.30,.105),.93,.29)
        self.wood=m('Oiled smoked walnut',(.179,.047,.013),.01,.39,.34,'walnut')
        self.perspex=m('Smoked display lens',(.004,.011,.009),.20,.24,.14,'lacquer')
        self.stock=m('Ivory scale stock',(.62,.53,.378),.015,.71,0,'fibre')
        self.ribbon=m('Mylar edge',(.041,.014,.006),.32,.38,.08,'lacquer')
        self.red=m('Ruby lens',(.295,.006,.002),.14,.23,.3,'lacquer')
        self.jewel=m('Indicator lens',(.026,.036,.028),.19,.21,.23,'lacquer')
        self.pin=m('Blackened pointer',(.003,.002,.001),.2,.38)
        self.glass=m('Faceplate glass',(.001,.001,.001),.85,.15,.15,'lacquer')

    def concentric(self,name,color,diameter,rough=.285):
        return self.material(name,color,.93,rough,.055,'spun',diameter,.79)

    def environment(self,world):
        t=world.node_tree
        sky=t.nodes['Background']
        env=node(t,'TexEnvironment',image=bitmap('studio_small_09_2k.hdr',False))
        orient=node(t,'Mapping')
        orient.inputs['Rotation'].default_value=(1.27,.14,2.46)
        link(t,node(t,'TexCoord'),'Generated',orient,0)
        link(t,orient,0,env,0)
        link(t,env,0,sky,0)
        sky.inputs[1].default_value=.072
