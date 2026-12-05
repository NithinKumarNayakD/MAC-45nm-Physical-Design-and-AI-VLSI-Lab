// Full Adder RTL Module
// Adds two 1-bit inputs (a, b) and carry-in (cin) to produce sum and carry-out (cout).
module full_adder (
    input  wire a,
    input  wire b,
    input  wire cin,
    output wire sum,
    output wire cout
);
    assign sum  = a ^ b ^ cin;
    assign cout = (a & b) | (b & cin) | (a & cin);
endmodule
