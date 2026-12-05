// Incorrect 4-Bit Adder (Demonstrates Carry-Width Bug)
// BUG: Output 'sum' is only 4 bits [3:0], so adding 15 + 1 (= 16 = 5'b10000)
// drops the MSB carry bit and wraps around to 4'b0000 (0)!
module adder_4bit (
    input  wire [3:0] a,
    input  wire [3:0] b,
    output wire [3:0] sum
);
    assign sum = a + b;
endmodule
