#version 440
layout(location=0) in vec2 qt_TexCoord0;
layout(location=0) out vec4 fragColor;
layout(std140,binding=0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float angle;
    float phase;
    vec2 pivot;
    float intensity;
};
layout(binding=1) uniform sampler2D source;
layout(binding=2) uniform sampler2D sweep;

void main(){
    vec2 p=qt_TexCoord0-pivot;
    float s=sin(angle),c=cos(angle);
    // Rotate the measured flange, leaving the studio card in room space.
    vec4 body=texture(source,mat2(c,-s,s,c)*p+pivot);
    vec4 reflected=texture(sweep,qt_TexCoord0);
    vec3 color=body.rgb/max(.001,body.a);
    float mask=smoothstep(.14,.62,dot(color,vec3(.25,.68,.07)))*reflected.a;
    float glint=intensity*mask*(1.+.045*sin(phase+2.*p.x));
    color+=glint*(reflected.rgb-vec3(.425,.425,.425));
    fragColor=qt_Opacity*vec4(clamp(color,0.,.994)*body.a,body.a);
}
