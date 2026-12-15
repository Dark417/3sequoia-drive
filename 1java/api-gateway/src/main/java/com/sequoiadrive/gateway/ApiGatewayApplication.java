package com.sequoiadrive.gateway;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

@SpringBootApplication
public class ApiGatewayApplication {
    public static void main(String[] args) {
        // JDK HttpClient connects only to the first address a name resolves to, and by default the JVM puts IPv4 first.
        // Node (graphql-gateway on `--host localhost`) listens on the first address the OS gives, which is ::1 on Windows.
        // "system" keeps the OS order, so `localhost` names the same address on both sides.
        if (System.getProperty("java.net.preferIPv6Addresses") == null) {
            System.setProperty("java.net.preferIPv6Addresses", "system");
        }
        SpringApplication.run(ApiGatewayApplication.class, args);
    }
}
