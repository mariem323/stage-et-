import static org.junit.jupiter.api.Assertions.assertEquals;
import org.junit.jupiter.api.Test;

public class Test_subtract {
    @Test
    public void testPositiveValues() {
        Calculator calculator = new Calculator();
        assertEquals(5, calculator.subtract(10, 5));
        assertEquals(3, calculator.subtract(7, 4));
    }

    @Test
    public void testNegativeValues() {
        Calculator calculator = new Calculator();
        assertEquals(-8, calculator.subtract(-3, -11));
        assertEquals(2, calculator.subtract(1, 3));
    }

    @Test
    public void testZero() {
        Calculator calculator = new Calculator();
        assertEquals(0, calculator.subtract(0, 0));
        assertEquals(-5, calculator.subtract(0, 5));
        assertEquals(5, calculator.subtract(5, 0));
    }

    @Test
    public void testBoundaryValues() {
        Calculator calculator = new Calculator();
        assertEquals(Integer.MIN_VALUE, calculator.subtract(Integer.MIN_VALUE, 1));
        assertEquals(Integer.MAX_VALUE, calculator.subtract(Integer.MAX_VALUE, -1));
    }
}