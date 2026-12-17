#version 440
layout(location=0) in vec2 qt_TexCoord0;
layout(location=0) out vec4 fragColor;
layout(std140,binding=0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float level;
    float peak;
    float drive;
    vec2 bulb;
};
layout(binding=1) uniform sampler2D source;
layout(binding=2) uniform sampler2D tungsten;
void main(){
    vec2 uv=qt_TexCoord0;
    vec4 plate=texture(source,uv);
    vec3 stock=plate.rgb/max(.001,plate.a);
    // Centre illumination plus spill from the two concealed lamps. Ink
    // remains absorptive while the paper warms up with filament current.
    vec2 g=uv-bulb;
    vec2 h=uv-vec2(1.-bulb.x,bulb.y);
    float fall=exp(-dot(g*g,vec2(15.,3.9)))+.87*exp(-dot(h*h,vec2(15.,3.9)));
    float bowl=1.-min(1.,dot((uv-.5)*(uv-.5),vec2(1.16,.84)));
    float power=.21+.23*bowl+.53*fall+.074*level+.13*peak;
    vec3 photons=texture(tungsten,vec2(clamp(power,.02,.985),.5)).rgb;
    float y=dot(stock,vec3(.2126,.7152,.0722));
    float transmission=smoothstep(.105,.49,y);
    float density=clamp(y/.548,.0,1.25);
    vec3 lit=photons*(.59+.45*density)*(.86+.137*bowl);
    lit+=vec3(.076,.050,.027)*(level+peak*.57)*fall;
    vec3 pigment=stock*vec3(1.13,.85,.56);
    vec3 color=mix(pigment,lit,transmission);
    // Soft shoulder before adding the glass, retaining a red scale sector.
    color-=.062*log(1.+exp((color-vec3(.954))/.062));
    color=mix(stock*.71,color,drive);
    fragColor=vec4(color,1.)*plate.a*qt_Opacity;
}
