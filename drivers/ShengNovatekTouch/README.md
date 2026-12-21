# ShengNovatekTouch

NT36532 touch protocol and sheng sensor configuration.

The tracker reports a contact on the first scan that meets the current
down threshold with at least two nodes above the noise floor in the same
region. Six sensitivity levels adapt to grounding conditions. Palm and
edge checks precede reporting. Each axis uses a One Euro filter. Established
contacts can retain their last position for up to three partial dropouts.

The first type 2 scan or the median of 72 type 4 scans supplies the initial
reference. The tracker adjusts it every ten quiet scans. The caller routes
stylus packets (0x1d) separately and requests a rebuild on lid open.
Sustained panel drift or full slot occupancy for 60 scans triggers a rebuild.

The device repository selects this component with its board inputs.
Build requirements and scope are documented in the [UniXNU site](https://unixnu.com/drivers/sheng-novatek-touch)
and [component catalog](https://unixnu.com/reference/components).
