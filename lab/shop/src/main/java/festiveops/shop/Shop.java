/** Lab | Boot one synthetic role and expose the load balancer health probe. */
package festiveops.shop;

import java.util.Set;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@SpringBootApplication
@RestController
public class Shop {
    Shop(@Value("${APP_ROLE}") String role) {
        if (!Set.of("checkout", "payment").contains(role)) {
            throw new IllegalArgumentException("APP_ROLE must be checkout or payment");
        }
    }

    /** Start HTTP with Spring arguments and fail startup on missing role settings. */
    public static void main(String[] args) {
        SpringApplication.run(Shop.class, args);
    }

    /** Return local health without simulating orders or blocking on downstream services. */
    @GetMapping("/health")
    String health() {
        return "ok";
    }
}
