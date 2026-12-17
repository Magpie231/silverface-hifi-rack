#version 440
layout(location=0) in vec2 qt_TexCoord0;
layout(location=0) out vec4 fragColor;
layout(std140,binding=0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float angle;
    float packRadius;
    float texel;
    vec2 pivot;
};
layout(binding=1) uniform sampler2D source;
layout(binding=2) uniform sampler2D ringMask;
void main(){
    vec2 v=qt_TexCoord0-pivot;
    float s=sin(angle),c=cos(angle);
    vec2 uv=mat2(c,-s,s,c)*v+pivot;
    vec4 wind=texture(source,uv);
    float r=length(v);
    float width=max(fwidth(r),texel);
    float coverage=1.-smoothstep(-.56*width,.56*width,r-packRadius);
    // Reveal the photographed/ray-traced oxide itself, including the
    // shadows cast by the registered flange. No generated winding pattern.
    float mask=texture(ringMask,uv).a;
    vec3 oxide=wind.rgb/max(wind.a,.001);
    oxide*=.71+.29*smoothstep(0.,2.4*width,packRadius-r);
    fragColor=vec4(oxide,1.)*(mask*coverage*qt_Opacity);
}
