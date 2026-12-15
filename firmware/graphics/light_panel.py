version = "2.1.0"

from graphics.colours import BLACK,RED,GREEN,BLUE

class LightPanel:

    # The Neopixel buffer is arranged in GRB sequence which 
    # we need to flip when writing RGB

    def write_grb(self,pos,r, g, b):
        br=self.brightness
        dest=self.buf
        dest[pos]=int(r*br)
        dest[pos+1]=int(g*br)
        dest[pos+2]=int(b*br)

    def write_rgb(self,pos,r, g, b):
        br=self.brightness
        dest=self.buf
        dest[pos]=int(g*br)
        dest[pos+1]=int(r*br)
        dest[pos+2]=int(b*br)

    def __init__(self, map, pixeltype, pixels, brightness=1):
        self.map = map
        self.get_offset = map.get_offset
        self.pixels = pixels
        self.buf = self.pixels.buf
        self.brightness = brightness
        if pixeltype == "GRB":
            print("GRB Pixels")
            self.write_col = self.write_grb
            self.colour_order = (0, 1, 2)   # buffer byte n takes colour[colour_order[n]]
        else:
            self.write_col = self.write_rgb
            self.colour_order = (1, 0, 2)
            print("RGB Pixels")
    
    def clear_col(self, colour=BLACK):
        # Same result as self.pixels.fill(colour) (NeoPixel GRB byte order), but
        # one buffer copy rather than a Python loop over every pixel
        pattern = bytes((int(colour[1]), int(colour[0]), int(colour[2])))
        self.buf[:] = pattern * self.map.pixels
        return

    def wash_col(self, colour):
        for p in range(0,self.map.pixel_bytes,3):
            if p[0]==0 and p[1]==0 and p[2]==0:
                self.write_col(p,colour[0],colour[1],colour[2])

    def set_brightness(self,brightness):
        if brightness<=0:
            brightness=0
        if brightness>1:
            brightness=1
        self.brightness=float(brightness)
            
    def clear_rgb(self,r=0,g=0,b=0):
        for p in range(0,self.map.pixel_bytes,3):
            self.write_col(p,r,g,b )

    def wash_rgb(self,r,g,b):
        for p in range(0,self.map.pixel_bytes,3):
            if p[0]==0 and p[1]==0 and p[2]==0:
                self.write_col(p,r,g,b)

    def display(self):
        brightness = self.brightness
        dest=self.buf
        for p in range(0,self.map.pixel_bytes):
            if brightness==0:
                dest[p]=0
            elif brightness==1:
                pass
            else:
                dest[p]=int(dest[p]*brightness)

    def render_light(self, source_x, source_y, colour, brightness, opacity):
        int_x = int(source_x)
        int_y = int(source_y)
        p = self.get_offset(int_x,int_y)
        dest = self.buf
        opacity = 1-opacity

        for i in range(0,3):
            dest[p+i]=int(min(255,(dest[p+i]*opacity) + (colour[i]*brightness)))
        return

    def _blend_pixel(self, x, y, colour, weight, keep):
        # weight and keep are fixed point: 256 = 1.0
        p = self.get_offset(x, y)
        dest = self.buf
        o = self.colour_order
        v = (dest[p] * keep + colour[o[0]] * weight) >> 8
        dest[p] = 255 if v > 255 else v
        v = (dest[p + 1] * keep + colour[o[1]] * weight) >> 8
        dest[p + 1] = 255 if v > 255 else v
        v = (dest[p + 2] * keep + colour[o[2]] * weight) >> 8
        dest[p + 2] = 255 if v > 255 else v

    def render_light_smooth(self, source_x, source_y, colour, brightness, opacity):
        """Like render_light, but a light between two pixels is shared between
        them in proportion to how close it is to each, so slow movement glides
        rather than stepping. x wraps around the panel width (handy for rings).
        Colours are RGB and the panel brightness is applied, as with write_col."""
        width = self.map.width
        x0 = int(source_x // 1)
        frac = int((source_x - x0) * 256)          # share for the next pixel, 0-256
        y = int(source_y)
        scale = int(brightness * self.brightness * 256)
        cover = int(opacity * 256)
        w1 = scale * frac >> 8
        c1 = cover * frac >> 8
        w0 = scale - w1
        c0 = cover - c1
        if w0 or c0:
            self._blend_pixel(x0 % width, y, colour, w0, 256 - c0)
        if w1 or c1:
            self._blend_pixel((x0 + 1) % width, y, colour, w1, 256 - c1)

    def show(self):
        self.pixels.write()

    def set_pixel_col(self,x,y,col):
        p = self.get_offset(x,y)
        self.write_col(p,col[0],col[1],col[2])

    def set_pixel_rgb(self, x, y, r, g, b):
        """Set one pixel at position (x,y) to a colour."""
        p = self.get_offset(x, y)
        self.write_col(p,r,g,b)
