import org.apache.camel.*;
import org.apache.camel.impl.DefaultCamelContext;
import org.apache.camel.builder.RouteBuilder;
import java.net.http.*;
import java.net.URI;
import java.util.*;
import java.util.concurrent.atomic.AtomicInteger;
public class CamelFixture {
 public static void main(String[] args) throws Exception {
  String mode=args[0], nonce=args[1]; var success=new AtomicInteger(); var error=new AtomicInteger();
  try(var context=new DefaultCamelContext()) {
   context.addRoutes(new RouteBuilder(){ public void configure(){
    onException(IllegalArgumentException.class).handled(true).process(e->{error.incrementAndGet();e.getMessage().setHeader(Exchange.HTTP_RESPONSE_CODE,400);e.getMessage().setBody("invalid");});
    from("jetty:http://0.0.0.0:18080/fixture").convertBodyTo(String.class).process(e->{var body=e.getMessage().getBody(String.class);if(!body.equals(nonce+":6"))throw new IllegalArgumentException("invalid fixture"); e.getMessage().setBody(body);e.getMessage().setHeader("FixtureNonce",nonce);}).to("seda:compute?waitForTaskToComplete=Always");
    from("seda:compute").process(e->{if(!nonce.equals(e.getMessage().getHeader("FixtureNonce")))throw new IllegalArgumentException("header"); success.incrementAndGet();e.getMessage().setBody(nonce+":42");});
   }});context.start();
   var client=HttpClient.newHttpClient(); boolean bad=mode.equals("invalid_route")||mode.equals("no_invalid_success"); var request=HttpRequest.newBuilder(URI.create("http://127.0.0.1:18080/fixture")).POST(HttpRequest.BodyPublishers.ofString(bad?"invalid":nonce+":6")).build(); var response=client.send(request,HttpResponse.BodyHandlers.ofString());
   if(bad){if(response.statusCode()!=400||!response.body().equals("invalid")||error.get()!=1||success.get()!=0)throw new AssertionError("invalid accepted");}
   else {if(response.statusCode()!=200||!response.body().equals(nonce+":42")||success.get()!=1||error.get()!=0)throw new AssertionError("valid not transformed");}
   context.stop();
  }
  System.out.println("BC01D_PASS");
 }
}
