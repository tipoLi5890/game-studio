// toon.gdshader: banded (cel) diffuse with a rim, for the courier and the rooftop props.
// Put it on a ShaderMaterial; albedo_texture is optional (white when unset). Shading happens in
// light(), so it follows every light the renderer gives the object; the band count, the shadow
// tint and the rim are uniforms to tune per material.
shader_type spatial;

uniform vec4 albedo : source_color = vec4(1.0);
uniform sampler2D albedo_texture : source_color, filter_linear_mipmap, hint_default_white;
uniform int bands : hint_range(1, 8) = 3;
uniform vec4 shadow_tint : source_color = vec4(0.55, 0.6, 0.75, 1.0);
uniform float rim_strength : hint_range(0.0, 1.0) = 0.25;
uniform float rim_width : hint_range(0.0, 1.0) = 0.3;

void fragment() {
	ALBEDO = albedo.rgb * texture(albedo_texture, UV).rgb;
	ROUGHNESS = 1.0;
	SPECULAR = 0.0;
}

void light() {
	float lit = clamp(dot(NORMAL, LIGHT), 0.0, 1.0) * ATTENUATION;
	float stepped = floor(lit * float(bands) + 0.5) / float(bands);
	vec3 tone = mix(shadow_tint.rgb, vec3(1.0), stepped);
	float rim = smoothstep(1.0 - rim_width, 1.0, 1.0 - clamp(dot(NORMAL, VIEW), 0.0, 1.0)) * rim_strength * stepped;
	DIFFUSE_LIGHT += ALBEDO * LIGHT_COLOR / PI * (tone * stepped + rim);
}
