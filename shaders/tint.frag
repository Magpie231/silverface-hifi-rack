#version 440
layout(location=0) in vec2 qt_TexCoord0;
layout(location=0) out vec4 fragColor;
layout(std140,binding=0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec4 tint;
    float textureAmount;
};
layout(binding=1) uniform sampler2D source;
void main(){
    vec4 mask=texture(source,qt_TexCoord0);
    float y=dot(mask.rgb,vec3(.2126,.7152,.0722))/max(.001,mask.a);
    vec3 filterColor=mix(vec3(1.),vec3(.60+.79*y),textureAmount);
    fragColor=vec4(tint.rgb*filterColor,tint.a)*mask.a*qt_Opacity;
}
