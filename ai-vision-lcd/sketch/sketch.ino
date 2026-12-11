#include <Arduino_RouterBridge.h>
#include "DFRobot_LcdDisplay.h"

// DFR0997 connected to UNO Q primary I2C bus: SDA (D20), SCL (D21), addr 0x2C
DFRobot_Lcd_IIC lcd(&Wire, 0x2c);
static bool lcdReady = false;

bool lcd_ping() {
  return lcdReady;
}

void lcd_clean() {
  lcd.cleanScreen();
}

void lcd_bg_color(uint32_t color) {
  lcd.setBackgroundColor(color);
}

uint8_t lcd_draw_string(uint16_t x, uint16_t y, String text, uint8_t fontSize, uint32_t color) {
  return lcd.drawString(x, y, text, fontSize, color);
}

void lcd_update_string(uint8_t id, uint16_t x, uint16_t y, String text, uint8_t fontSize, uint32_t color) {
  lcd.updateString(id, x, y, text, fontSize, color);
}

uint8_t lcd_create_bar(uint16_t x, uint16_t y, uint16_t w, uint8_t h, uint32_t color) {
  return lcd.creatBar(x, y, w, h, color);
}

void lcd_set_bar(uint8_t id, uint16_t value) {
  lcd.setBarValue(id, value);
}

uint8_t lcd_draw_rect(int16_t x, int16_t y, int16_t w, int16_t h, uint8_t borderW, uint32_t borderColor, uint8_t fill, uint32_t fillColor, uint8_t rounded) {
  return lcd.drawRect(x, y, w, h, borderW, borderColor, fill, fillColor, rounded);
}

uint8_t lcd_draw_line(int16_t x0, int16_t y0, int16_t x1, int16_t y1, uint8_t width, uint32_t color) {
  return lcd.drawLine(x0, y0, x1, y1, width, color);
}

void setup() {
  pinMode(LED_BUILTIN, OUTPUT);

  // Wait for DFR0997 onboard MCU to boot and respond on I2C
  for (int attempt = 0; attempt < 20; attempt++) {
    if (lcd.begin()) {
      lcdReady = true;
      break;
    }
    delay(500);
  }

  if (lcdReady) {
    lcd.cleanScreen();
    delay(300);
    lcd.setBackgroundColor(BLACK);
    lcd.drawString(24, 105, "AI Vision HUD - Booting...", 1, CYAN);
  }

  Bridge.begin();

  // Execute all I2C LCD calls safely on the main loop() thread
  Bridge.provide_safe("lcd_ping", lcd_ping);
  Bridge.provide_safe("lcd_clean", lcd_clean);
  Bridge.provide_safe("lcd_bg_color", lcd_bg_color);
  Bridge.provide_safe("lcd_draw_string", lcd_draw_string);
  Bridge.provide_safe("lcd_update_string", lcd_update_string);
  Bridge.provide_safe("lcd_create_bar", lcd_create_bar);
  Bridge.provide_safe("lcd_set_bar", lcd_set_bar);
  Bridge.provide_safe("lcd_draw_rect", lcd_draw_rect);
  Bridge.provide_safe("lcd_draw_line", lcd_draw_line);
}

void loop() {
  delay(10);
}
