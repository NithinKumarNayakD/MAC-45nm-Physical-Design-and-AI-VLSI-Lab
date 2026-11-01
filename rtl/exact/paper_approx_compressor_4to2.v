module paper_approx_compressor_4to2 (
    input  x1,
    input  x2,
    input  x3,
    input  x4,
    output sum,
    output carry
);

    assign sum = (x1 ^ x2) ^ (x3 ^ x4);

    assign carry = (x1 & x2) | (x3 & x4);

endmodule