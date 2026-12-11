  #include <Arduino.h>
  #include <EEPROM.h>
  #include <Wire.h>
  
  // Condicionales para que funcione correctamente en ESP8266
  #ifdef ARDUINO_ARCH_ESP32
    #include <WiFi.h>
    #include <WebServer.h>
    WebServer server(80);
  #else
    #include <ESP8266WiFi.h>
    #include <ESP8266WebServer.h>
    ESP8266WebServer server(80);
  #endif
  
  String leerStringDeEEPROM(int direccion)
  {
      String cadena = "";
      char caracter = EEPROM.read(direccion);
      int i = 0;
      while (caracter != '\0' && i < 100)
      {
          cadena += caracter;
          i++;
          caracter = EEPROM.read(direccion + i);
      }
      return cadena;
  }
  
  void escribirStringEnEEPROM(int direccion, String cadena)
  {
      int longitudCadena = cadena.length();
      for (int i = 0; i < longitudCadena; i++)
      {
          EEPROM.write(direccion + i, cadena[i]);
      }
      EEPROM.write(direccion + longitudCadena, '\0'); 
      EEPROM.commit();                               
  }
  
  void handleRoot()
  {
      String html = "<html><body>";
      html += "<form method='POST' action='/wifi'>";
      html += "Red Wi-Fi: <input type='text' name='ssid'><br>";
      html += "Contraseña: <input type='password' name='password'><br>";
      html += "<input type='submit' value='Conectar'>";
      html += "</form></body></html>";
      server.send(200, "text/html", html);
  }
  
  int posW = 50;
  void handleWifi()
  {
      String ssid = server.arg("ssid");
      String password = server.arg("password");
      Serial.print("Conectando a la red Wi-Fi ");
      Serial.println(ssid);
      Serial.print("Clave Wi-Fi ");
      Serial.println(password);
      Serial.print("...");
      WiFi.disconnect(); 
      WiFi.begin(ssid.c_str(), password.c_str()); // El canal 6 se quitó para permitir que busque automáticamente
  
      int cnt = 0;
      while (WiFi.status() != WL_CONNECTED && cnt < 8)
      {
          delay(1000);
          Serial.print(".");
          cnt++;
      }
  
      if (WiFi.status() == WL_CONNECTED)
      {
          Serial.print("Guardando en memoria eeprom...");
          String varsave = leerStringDeEEPROM(300);
          if (varsave == "a") {
              posW = 0;
              escribirStringEnEEPROM(300, "b");
          }
          else{
              posW=50;
              escribirStringEnEEPROM(300, "a");
          }
          escribirStringEnEEPROM(0 + posW, ssid);
          escribirStringEnEEPROM(100 + posW, password);
  
          Serial.println("Conexión establecida");
          server.send(200, "text/plain", "Conexión establecida");
      }
      else
      {
          Serial.println("Conexión no establecida");
          server.send(200, "text/plain", "Conexión no establecida");
      }
  }
  
  bool lastRed()
  { 
      for (int psW = 0; psW <= 50; psW += 50)
      {
          String usu = leerStringDeEEPROM(0 + psW);
          String cla = leerStringDeEEPROM(100 + psW);
          Serial.println("Intentando red:");
          Serial.println(usu);
          WiFi.disconnect();
          WiFi.begin(usu.c_str(), cla.c_str());
          
          int cnt = 0;
          while (WiFi.status() != WL_CONNECTED && cnt < 10)
          {
              delay(1000);
              Serial.print(".");
              cnt++;
          }
          if (WiFi.status() == WL_CONNECTED){
              Serial.println("\nConectado a Red Wifi");
              Serial.println(WiFi.localIP());
              break;
          }
      }
      if (WiFi.status() == WL_CONNECTED)
          return true;
      else
          return false;
  }
  
  void initAP(const char *apSsid, const char *apPassword)
  { 
      WiFi.mode(WIFI_AP);
      WiFi.softAP(apSsid, apPassword);
  
      server.on("/", handleRoot);
      server.on("/wifi", handleWifi);
  
      server.begin();
      Serial.println("Servidor web iniciado en IP: 192.168.4.1");
  }
  
  void loopAP()
  {
      server.handleClient();
  }
  
  void intentoconexion(const char *apname, const char *appassword)
  {
      EEPROM.begin(512);
      Serial.println("Ingresando a intentoconexion...");
      
      if (!lastRed())
      {                               
          Serial.println("Conectarse desde su celular a la red creada");
          Serial.println("en el navegador colocar la ip:");
          Serial.println("192.168.4.1");
          initAP(apname, appassword); 
      }
      else 
      {
          // ¡NUEVO! Iniciar el servidor web también cuando se conecta al router local.
          // Esto evita la Exception 28 en el loop().
          server.on("/", handleRoot);
          server.on("/wifi", handleWifi);
          server.begin();
          Serial.print("Servidor web iniciado en IP local: ");
          Serial.println(WiFi.localIP());
      }
      
      while (WiFi.status() != WL_CONNECTED) 
      {
          loopAP(); 
      }
  }
