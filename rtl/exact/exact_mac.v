module exact_mac (
    input signed [7:0] a,
    input signed [7:0] b,
    input signed [31:0] acc_in,
    output signed [31:0] mac_out
);

    wire signed [15:0] product;

    assign product = a * b;

    assign mac_out = acc_in + {{16{product[15]}}, product};

endmodule