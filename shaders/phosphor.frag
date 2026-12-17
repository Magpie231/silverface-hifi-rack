#version 440
layout(location=0) in vec2 qt_TexCoord0;
layout(location=0) out vec4 fragColor;
layout(std140,binding=0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec2 texel;
    vec4 glow;
    float etch;
};
layout(binding=1) uniform sampler2D source;
void main(){
    vec2 uv=qt_TexCoord0;
    vec4 ink=texture(source,uv);
    float halo=0.;
    for (int i=-2;i<=2;i++) {
        for (int j=-2;j<=2;j++) {
            vec2 offset=vec2(float(i),float(j));
            halo+=texture(source,uv+offset*texel*2.).a*exp(-.38*dot(offset,offset));
        }
    }
    float a=clamp(.081*halo,0.,.72);
    float line=1.-etch*.095*(.5+.5*sin(3.14159265*uv.y/texel.y));
    fragColor=qt_Opacity*(ink*vec4(vec3(line),1.)+glow*a*(1.-ink.a));
}
