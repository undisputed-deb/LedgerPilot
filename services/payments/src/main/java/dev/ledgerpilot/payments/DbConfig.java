package dev.ledgerpilot.payments;

import java.net.URI;
import javax.sql.DataSource;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.jdbc.DataSourceBuilder;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/** Builds the pool from env DATABASE_URL (postgresql://user:pass@host:port/db). */
@Configuration
class DbConfig {

    record Jdbc(String url, String user, String password) {}

    static Jdbc parse(String databaseUrl) {
        URI u = URI.create(databaseUrl);
        String info = u.getUserInfo(); // decoded
        int i = info == null ? -1 : info.indexOf(':');
        String user = i < 0 ? info : info.substring(0, i);
        String pass = i < 0 ? null : info.substring(i + 1);
        int port = u.getPort() < 0 ? 5432 : u.getPort();
        String query = u.getRawQuery() == null ? "sslmode=require" : u.getRawQuery();
        return new Jdbc("jdbc:postgresql://" + u.getHost() + ":" + port + u.getRawPath() + "?" + query, user, pass);
    }

    @Bean
    DataSource dataSource(@Value("${DATABASE_URL}") String databaseUrl) {
        Jdbc j = parse(databaseUrl);
        return DataSourceBuilder.create().url(j.url()).username(j.user()).password(j.password()).build();
    }
}
