#version 440
layout(location=0) in vec2 qt_TexCoord0;
layout(location=0) out vec4 fragColor;
layout(std140,binding=0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float phase;
    float level;
};
layout(binding=1) uniform sampler2D source;
layout(binding=2) uniform sampler2D normalMap;
layout(binding=3) uniform sampler2D roughness;
void main() {
    vec2 uv=qt_TexCoord0;
    vec4 normals=texture(normalMap,uv);
    vec2 n=normals.xy/max(normals.a,.001)*2.-1.;
    float rough=texture(roughness,uv).r;
    vec4 spec=texture(source,uv+vec2(.0024*sin(phase),.00095*level)+n*.004);
    float fresnel=clamp(dot(n,n)*1.35,.0,1.);
    float energy=dot(spec.rgb,vec3(.22,.71,.07));
    float a=clamp((.94-rough)*energy*1.28+.085*fresnel,0.,.45);
    fragColor=vec4(mix(vec3(.90,.938,.96),vec3(1.,.94,.85),level),1.)*a*qt_Opacity*normals.a;
}
