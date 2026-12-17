#version 440
layout(location=0) in vec2 qt_TexCoord0;
layout(location=0) out vec4 fragColor;
layout(std140,binding=0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float phase;
    vec4 topPlate;
    vec4 receiver;
};
layout(binding=1) uniform sampler2D source;

float reflection(vec4 r, vec2 uv) {
    vec2 p=(uv-r.xy)/r.zw;
    vec2 f=smoothstep(vec2(0.),vec2(.009),p)*smoothstep(vec2(0.),vec2(.009),1.-p);
    float band=p.x+.17*p.y-.53-.40*sin(phase*.999);
    return f.x*f.y*(exp(-band*band*57.)-.21);
}
void main() {
    vec4 metal=texture(source,qt_TexCoord0);
    float amount=reflection(topPlate,qt_TexCoord0)+reflection(receiver,qt_TexCoord0);
    float luma=dot(metal.rgb,vec3(.2126,.7152,.0722));
    metal.rgb+=vec3(1.,.962,.9)*(.029*amount)*smoothstep(.20,.66,luma);
    fragColor=metal*qt_Opacity;
}
