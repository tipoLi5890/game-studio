// hit_flash.gdshader: blends a sprite towards one colour and keeps its shape, for a courier who
// takes a hit or a parcel that is picked. Set `flash_amount` once, then tween it from 1 to 0:
//   sprite.material.set_shader_parameter("flash_amount", 0.0)
//   create_tween().tween_property(sprite.material, "shader_parameter/flash_amount", 0.0, 0.12).from(1.0)
// A tween on a parameter the material has never had set is refused ("does not exist").
// A material saved in a scene is shared by every instance of it: turn on resource_local_to_scene
// on the material (or duplicate it) so one courier flashes, not all of them.
shader_type canvas_item;

uniform vec4 flash_color : source_color = vec4(1.0, 1.0, 1.0, 1.0);
// 0 the sprite as drawn, 1 the flash colour wherever the sprite is visible.
uniform float flash_amount : hint_range(0.0, 1.0) = 0.0;

void fragment() {
	COLOR.rgb = mix(COLOR.rgb, flash_color.rgb, flash_amount * flash_color.a);
}
